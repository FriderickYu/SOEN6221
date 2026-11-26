#!/usr/bin/env python3
"""SOEN6221 read-only and reproducible quantitative analysis (approved specification).

Inputs: frozen event-level analysis CSV and Group B PR-level CSV.
Primary descriptive uncertainty: stratified event-SRS Taylor linearization with
finite-population correction. PR-level dependence robustness: stratified, calibrated
PR multiplier bootstrap (an approximation, NOT exact design-based inference).
RQ2 inference: inverse-probability-weighted logistic GEE (PR-robust covariance,
repository fixed effects) and two-sided Holm-adjusted planned pairwise contrasts.
Source CSVs are never modified. Python 3.11+, numpy, pandas, scipy, statsmodels, matplotlib.

Run: python analysis.py --events events.csv --group-b group_b_prs.csv --out output/
"""
from __future__ import annotations
import argparse
import hashlib
import json
import platform
from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from scipy.stats import norm, chi2
import statsmodels
import statsmodels.api as sm
from statsmodels.genmod.generalized_estimating_equations import GEE
from statsmodels.genmod.cov_struct import Independence
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SEED = 6221
TYPES = ["TOOL", "WORKFLOW", "RUNTIME_PROMPT"]
OPCOLS = ["test_added", "test_modified", "test_removed"]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def finite_number(x):
    if isinstance(x, (int, float, np.number)):
        return float(x)
    return x


def rate(df, numerator, denominator, weight="weight"):
    d = df.loc[denominator, weight].sum()
    return float(df.loc[numerator, weight].sum() / d) if d else float("nan")


def validate_events(e):
    asserts = {}
    asserts["unique_event_id"] = bool(e.event_id.is_unique)
    asserts["PR_key_consistent"] = bool((e.pr_key == e.repository + "#" + e.pr_number.astype(str)).all())
    asserts["stratum_consistent"] = bool((e.stratum == e.repository + "|" + e.harness_type).all())
    asserts["types_valid"] = bool(e.harness_type.isin(TYPES).all())
    asserts["behavior_labels_valid"] = bool(e.behavior_changed.isin(["YES", "NO", "AMBIGUOUS"]).all())
    asserts["correspondence_on_yes_only"] = bool((e.loc[e.behavior_changed != "YES", "test_correspondence"] == "").all())
    asserts["correspondence_yes_labels_valid"] = bool(e.loc[e.behavior_changed == "YES", "test_correspondence"].isin(["YES", "NO", "AMBIGUOUS"]).all())
    asserts["weights_inverse_prob"] = bool(np.allclose(e.weight.to_numpy(float), 1/e.pi_event.to_numpy(float),rtol=1e-8,atol=1e-8))
    asserts["weights_stratum_formula"] = bool(np.allclose(e.weight.to_numpy(float), e.N_h/e.n_h,atol=1e-8))
    asserts["unique_pr_type"] = bool(~e.duplicated(["pr_key","harness_type"]).any())
    grouped = e.groupby("stratum", observed=True).agg(actual=("event_id","size"), recorded_n=("n_h","first"), N=("N_h","first"), sum_w=("weight","sum"),n_unique=("n_h","nunique"),N_unique=("N_h","nunique"))
    asserts["stratum_n_correct"] = bool((grouped.actual == grouped.recorded_n).all())
    asserts["stratum_metadata_consistent"] = bool(((grouped.n_unique==1)&(grouped.N_unique==1)).all())
    asserts["stratum_weight_totals"] = bool(np.allclose(grouped.sum_w, grouped.N,atol=1e-7))
    asserts["all_weights_finite_positive"] = bool(np.isfinite(e.weight).all() and (e.weight > 0).all())
    asserts["test_operations_on_yes_only"] = bool((e.loc[e.test_correspondence != "YES", OPCOLS]=="").all().all())
    asserts["test_operations_yes_no"] = bool(e.loc[e.test_correspondence == "YES", OPCOLS].isin(["YES","NO"]).all().all())
    asserts["test_yes_has_operation"] = bool((e.loc[e.test_correspondence=="YES",OPCOLS]=="YES").any(axis=1).all())
    assert all(asserts.values()), {k:v for k,v in asserts.items() if not v}
    return asserts,grouped


def bootstrap_events(e, B=8000, seed=SEED):
    """Exploratory linearized PR multiplier replicates.

    For event i in stratum h and PR c, w*_ib=w_i[(1-a_h)+a_h*z_bc/zbar_bh],
    a_h=sqrt(1-n_h/N_h), z_bc ~ Exponential(1).
    This preserves each event stratum's sum of weights exactly and shares shocks
    across all events from one PR. This is NOT an exact design-unbiased variance
    estimator for the original cross-stratum event SRS sampling design.
    """
    pr_id, prs = pd.factorize(e.pr_key, sort=True)
    st_id, sts = pd.factorize(e.stratum, sort=True)
    n=len(e);weight=e.weight.to_numpy(float)
    N=e.N_h.to_numpy(float);nh=e.n_h.to_numpy(float)
    fpc=np.sqrt(np.maximum(0,1-nh/N))
    rng=np.random.default_rng(seed)
    z=rng.exponential(size=(B,len(prs)))
    mult=np.zeros((B,n),dtype=np.float64)
    for k in range(len(sts)):
        idx=np.flatnonzero(st_id==k)
        zpart=z[:,pr_id[idx]]
        normalized=zpart/zpart.mean(axis=1,keepdims=True)
        mult[:,idx]=(1-fpc[idx[0]])+fpc[idx[0]]*normalized
    assert (mult>=-1e-9).all()
    W=mult*weight[None,:]
    for k in range(len(sts)):
        idx=st_id==k
        assert np.max(abs(W[:,idx].sum(axis=1)-weight[idx].sum()))<1e-6
    return W


def boot_rate(W,num,den):
    num=np.asarray(num,dtype=float);den=np.asarray(den,dtype=float)
    d=W@den
    return np.divide(W@num,d,out=np.full(len(W),np.nan),where=d>0)


def ci(x):
    y=np.asarray(x,dtype=float);y=y[np.isfinite(y)]
    return [float(v) for v in np.quantile(y,[0.025,0.975])]


def event_srs_linearized_ci(e, num, den):
    """Taylor-linearized 95% CI for the actual stratified event-SRS design.

    Numerator and denominator are event-level 0/1 indicators. For a ratio R,
    z_i=y_i-R*x_i, Var(R)~[sum_h N_h^2(1-f_h)s_h^2(z)/n_h]/Xhat^2.
    Selection was independent SRS within repository-by-type strata, not a PR PSU design;
    this is a design-based diagnostic alongside the PR-multiplier interval.
    """
    w=e.weight.to_numpy(float)
    y=np.asarray(num,float);x=np.asarray(den,float)
    est=float((w*y).sum()/(w*x).sum())
    z=y-est*x
    variance=0.0
    for h,g in e.groupby("stratum",sort=False):
        ii=g.index.to_numpy()
        N=int(g.N_h.iloc[0]);n=int(g.n_h.iloc[0])
        if n>1:
            variance+=(N**2)*(1-n/N)*np.var(z[ii],ddof=1)/n
    se=float(np.sqrt(variance)/(w*x).sum())
    clamped=[max(0.0,est-1.96*se),min(1.0,est+1.96*se)]
    # An optional logit-scale interval keeps endpoints in [0,1] for near-boundary estimates.
    if 0 < est < 1:
        selog=se/(est*(1-est))
        logodds=np.log(est/(1-est))
        logit_ci=[float(1/(1+np.exp(-(logodds+q*1.96*selog)))) for q in (-1,1)]
    else:
        logit_ci=None
    return {"rate":est,"se":se,"ci_low":clamped[0],"ci_high":clamped[1],
            "ci_linear_unclamped":[est-1.96*se,est+1.96*se],"ci_logit_sensitivity":logit_ci}


def event_srs_difference_ci(e,num_a,den_a,num_b,den_b):
    """Design-based Taylor 95% CI for two ratio estimators' difference.

    It includes covariance from shared event samples via a per-event influence function.
    For disjoint harness types, their samples are in distinct independent strata.
    """
    w=e.weight.to_numpy(float)
    ya=np.asarray(num_a,dtype=float); xa=np.asarray(den_a,dtype=float)
    yb=np.asarray(num_b,dtype=float); xb=np.asarray(den_b,dtype=float)
    Xa=float((w*xa).sum()); Xb=float((w*xb).sum())
    Ra=float((w*ya).sum()/Xa); Rb=float((w*yb).sum()/Xb)
    z=(ya-Ra*xa)/Xa - (yb-Rb*xb)/Xb
    var=0.0
    for _,g in e.groupby("stratum",sort=False):
        idx=g.index.to_numpy(); Nh=int(g.N_h.iloc[0]); nh=int(g.n_h.iloc[0])
        if nh>1:
            var+=Nh**2*(1-nh/Nh)*np.var(z[idx],ddof=1)/nh
    se=float(np.sqrt(var)); d=Ra-Rb
    return {"difference":d,"se":se,"ci_low":max(-1.0,d-1.96*se),"ci_high":min(1.0,d+1.96*se)}


def cohen_kappa(actual,pred):
    # Permits mixed labels including AMBIGUOUS, using Cohen's nominal kappa.
    a=pd.Series(actual).astype(str);b=pd.Series(pred).astype(str);n=len(a)
    if not n:return {"n":0,"agreement":None,"kappa":None}
    labels=sorted(set(a)|set(b));po=float((a.to_numpy()==b.to_numpy()).mean());
    pa=a.value_counts(normalize=True);pb=b.value_counts(normalize=True)
    pe=float(sum(pa.get(x,0)*pb.get(x,0) for x in labels))
    k=(po-pe)/(1-pe) if pe<1-1e-14 else None
    matrix=pd.crosstab(pd.Categorical(a,categories=labels),pd.Categorical(b,categories=labels),dropna=False)
    return {"n":int(n),"matches":int(round(po*n)),"agreement":po,"kappa":k,"labels":labels,"confusion":matrix.to_numpy().tolist()}


def regression(e):
    v=e.loc[(e.behavior_changed=="YES") & (e.test_correspondence.isin(["YES","NO"]))].copy()
    v["y"]=(v.test_correspondence=="YES").astype(int)
    v["harness_type"]=pd.Categorical(v.harness_type,categories=["RUNTIME_PROMPT","TOOL","WORKFLOW"])
    v["repository"]=pd.Categorical(v.repository,categories=sorted(v.repository.unique()))
    # The GEE independence working model plus sandwich covariance is cluster-robust.
    from patsy import dmatrix
    formula="C(harness_type, Treatment(reference='RUNTIME_PROMPT')) + C(repository)"
    X=dmatrix(formula,v,return_type="dataframe")
    # scipy/statmodels GEE accepts inverse inclusion weights; groups are PRs.
    fit=GEE(v.y.to_numpy(),X,groups=v.pr_key.to_numpy(),family=sm.families.Binomial(),cov_struct=Independence(),weights=v.weight.to_numpy(float)).fit(maxiter=200)
    names=list(X.columns)
    t=next(x for x in names if 'harness_type' in x and '[T.TOOL]' in x)
    w=next(x for x in names if 'harness_type' in x and '[T.WORKFLOW]' in x)
    C=np.zeros((3,len(names)))
    C[0,names.index(t)]=1
    C[1,names.index(w)]=1
    C[2,names.index(w)]=1;C[2,names.index(t)]=-1
    coefficients=np.asarray(fit.params)
    cov=np.asarray(fit.cov_params())
    coef=C@coefficients;se=np.sqrt(np.diag(C@cov@C.T));z=coef/se
    p=2*norm.sf(abs(z))
    order=np.argsort(p);adjusted=np.empty(len(p));maxadj=0
    for rank,i in enumerate(order):
        maxadj=max(maxadj,p[i]*(len(p)-rank));adjusted[i]=min(1,maxadj)
    contrasts=[]
    for i,label in enumerate(["TOOL minus RUNTIME_PROMPT","WORKFLOW minus RUNTIME_PROMPT","WORKFLOW minus TOOL"]):
        contrasts.append({"contrast":label,"log_odds":float(coef[i]),"se":float(se[i]),"odds_ratio":float(np.exp(coef[i])),"or_ci_low":float(np.exp(coef[i]-1.96*se[i])),"or_ci_high":float(np.exp(coef[i]+1.96*se[i])),"p_value":float(p[i]),"holm_p":float(adjusted[i])})
    # Robust overall 2-df Wald test for harness type after adjusting for repository.
    B=C[:2]
    b=B@coefficients
    V=B@cov@B.T
    chi=float(b@np.linalg.solve(V,b))
    global_test={"wald_chi_square":chi,"df":2,"p_value":float(chi2.sf(chi,2))}
    coeffs=[{"term":n,"coefficient":float(fit.params.iloc[i]),"se_robust":float(fit.bse.iloc[i]),"p_value":float(fit.pvalues.iloc[i])} for i,n in enumerate(names)]
    return {"n_events":len(v),"n_prs":int(v.pr_key.nunique()),"formula":formula,"fitted":bool(fit.converged),"covariance":"GEE independence working model, PR-cluster sandwich","coefficients":coeffs,"contrasts":contrasts,"overall_harness_type_test":global_test}


def one_per_pr(e,seed=SEED):
    rng=np.random.default_rng(seed)
    indices=[]
    for _,grp in e.groupby("pr_key",sort=True):
        indices.append(int(rng.choice(grp.index.to_numpy())))
    s=e.loc[indices].copy(); multiplicity=e.pr_key.map(e.pr_key.value_counts())
    s["multiplicity_adjusted_weight"]=s.weight*multiplicity.loc[s.index].to_numpy()
    n=(s.behavior_changed=="YES")&(s.test_correspondence=="YES")
    d=(s.behavior_changed=="YES")&(s.test_correspondence.isin(["YES","NO"]))
    by_type={}
    for typ in TYPES:
        mask=s.harness_type==typ
        dd=d&mask;nn=n&mask
        by_type[typ]={"sampled_events":int(mask.sum()),"eligible":int(dd.sum()),"rate_weighted":rate(s,nn,dd,"multiplicity_adjusted_weight")}
    return {"seed":seed,"selected_prs":len(s),"rate_multiplicity_adjusted":rate(s,n,d,"multiplicity_adjusted_weight"),"rate_with_original_weights":rate(s,n,d,"weight"),"by_harness_type":by_type}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--events",default="/mnt/data/events.csv")
    ap.add_argument("--group-b",default="/mnt/data/group_b_prs.csv")
    ap.add_argument("--out",default="/mnt/data/soen6221_analysis_audit")
    ap.add_argument("--replicates",type=int,default=8000)
    args=ap.parse_args()
    dest=Path(args.out);dest.mkdir(parents=True,exist_ok=True)
    e=pd.read_csv(args.events,keep_default_na=False)
    g=pd.read_csv(args.group_b,keep_default_na=False)
    checks,st=validate_events(e)
    W=bootstrap_events(e,args.replicates)
    w=e.weight.to_numpy(float)
    qual=(e.behavior_changed=="YES").to_numpy()
    det=qual & e.test_correspondence.isin(["YES","NO"]).to_numpy()
    yes=qual & (e.test_correspondence=="YES").to_numpy()
    amb=qual & (e.test_correspondence=="AMBIGUOUS").to_numpy()
    ambiguous=(e.behavior_changed=="AMBIGUOUS").to_numpy()

    rq1={"n_sample_events":len(e),"n_distinct_prs":int(e.pr_key.nunique()),"n_frame_events":int(st.N.sum()),"qualifying_yes":int(qual.sum()),"qualification_no":int((e.behavior_changed=="NO").sum()),"qualification_ambiguous":int(ambiguous.sum()),"determinate":int(det.sum()),"correspondence_yes":int(yes.sum()),"correspondence_no":int((det&~yes).sum()),"correspondence_ambiguous":int(amb.sum()),"unweighted_rate":float(yes.sum()/det.sum()),"weighted_rate":float(w[yes].sum()/w[det].sum()),"ci_95":ci(boot_rate(W,yes,det)),"weight_numerator":float(w[yes].sum()),"weight_denominator":float(w[det].sum())}
    rq1["event_SRS_linearized_CI"] = event_srs_linearized_ci(e,yes,det)
    rq1["primary_ci_95"]=[rq1["event_SRS_linearized_CI"]["ci_low"],rq1["event_SRS_linearized_CI"]["ci_high"]]
    # Ambiguity bounds keep primary qualification definition; next add qualification-ambiguous events to denominator.
    rq1["ambiguous_correspondence_lower"]=float(w[yes].sum()/w[qual].sum())
    rq1["ambiguous_correspondence_upper"]=float((w[yes].sum()+w[amb].sum())/w[qual].sum())
    rq1["all_ambiguity_lower"]=float(w[yes].sum()/w[qual|ambiguous].sum())
    rq1["all_ambiguity_upper"]=float((w[yes].sum()+w[amb].sum()+w[ambiguous].sum())/w[qual|ambiguous].sum())

    results=[];boot_by_type={}
    for typ in TYPES:
        mask=(e.harness_type==typ).to_numpy()
        n=mask&yes;d=mask&det
        r=boot_rate(W,n,d);boot_by_type[typ]=r
        results.append({"harness_type":typ,"n_sample":int(mask.sum()),"n_qualifying_determinate":int(d.sum()),"n_yes":int(n.sum()),"n_no":int((d&~n).sum()),"rate_unweighted":float(n.sum()/d.sum()),"rate_weighted":float(w[n].sum()/w[d].sum()),"ci_low":ci(r)[0],"ci_high":ci(r)[1],"event_SRS_ci_low":event_srs_linearized_ci(e,n,d)["ci_low"],"event_SRS_ci_high":event_srs_linearized_ci(e,n,d)["ci_high"],"event_SRS_ci_logit":event_srs_linearized_ci(e,n,d)["ci_logit_sensitivity"]})
    rq2=pd.DataFrame(results)
    diffs=[]
    for A,B in [("TOOL","RUNTIME_PROMPT"),("WORKFLOW","RUNTIME_PROMPT"),("WORKFLOW","TOOL")]:
        x=rq2.set_index("harness_type");r=boot_by_type[A]-boot_by_type[B]
        mask_a=(e.harness_type==A).to_numpy();mask_b=(e.harness_type==B).to_numpy()
        dc=event_srs_difference_ci(e,mask_a&yes,mask_a&det,mask_b&yes,mask_b&det)
        diffs.append({"contrast":f"{A} minus {B}","difference_pp":100*(float(x.loc[A,"rate_weighted"])-float(x.loc[B,"rate_weighted"])),"primary_ci_low_pp":100*dc["ci_low"],"primary_ci_high_pp":100*dc["ci_high"],"bootstrap_ci_low_pp":100*ci(r)[0],"bootstrap_ci_high_pp":100*ci(r)[1]})

    repo_rows=[]
    for repo in sorted(e.repository.unique()):
        for typ in TYPES:
            m=((e.repository==repo)&(e.harness_type==typ)).to_numpy()
            n=m&yes;d=m&det;vals=boot_rate(W,n,d)
            repo_rows.append({"repository":repo,"harness_type":typ,"n_sample":int(m.sum()),"n_qualifying_determinate":int(d.sum()),"n_yes":int(n.sum()),"rate_weighted":float(w[n].sum()/w[d].sum()),"ci_low":ci(vals)[0],"ci_high":ci(vals)[1],"primary_ci_low":event_srs_linearized_ci(e,n,d)["ci_low"],"primary_ci_high":event_srs_linearized_ci(e,n,d)["ci_high"]})
    repo_rq2=pd.DataFrame(repo_rows)
    rq3=[]
    for col in OPCOLS:
        op=(e[col]=="YES").to_numpy();n=op&yes;reps=boot_rate(W,n,yes)
        rq3.append({"operation":col,"n_yes":int(n.sum()),"n_eligible":int(yes.sum()),"rate_unweighted":float(n.sum()/yes.sum()),"rate_weighted":float(w[n].sum()/w[yes].sum()),"ci_low":ci(reps)[0],"ci_high":ci(reps)[1],"event_SRS_ci_low":event_srs_linearized_ci(e,n,yes)["ci_low"],"event_SRS_ci_high":event_srs_linearized_ci(e,n,yes)["ci_high"],"event_SRS_ci_logit":event_srs_linearized_ci(e,n,yes)["ci_logit_sensitivity"]})
    rq3=pd.DataFrame(rq3)
    operation_combo=e.loc[yes].assign(operation_combo=lambda z:z[OPCOLS].apply(lambda r:"+".join(k.replace("test_","").upper() for k in OPCOLS if r[k]=="YES"),axis=1)).groupby("operation_combo").agg(n=("event_id","size"),estimated_total=("weight","sum")).reset_index()
    operation_combo["weighted_share"]=operation_combo.estimated_total/float(w[yes].sum())

    reg=regression(e)
    # A one-per-PR sensitivity drops within-PR replication and compensates for the
    # additional uniform random selection by multiplying inverse inclusion weights by
    # the number of sampled events in the PR. Its target can differ due to randomness.
    unweighted_by_type={typ:float(yes[(e.harness_type==typ).to_numpy()].sum()/det[(e.harness_type==typ).to_numpy()].sum()) for typ in TYPES}
    sensitivity={"unweighted_rate":rq1["unweighted_rate"],"unweighted_by_type":unweighted_by_type,"one_per_pr":one_per_pr(e),"ambiguous_correspondence_lower":rq1["ambiguous_correspondence_lower"],"ambiguous_correspondence_upper":rq1["ambiguous_correspondence_upper"],"all_ambiguity_lower":rq1["all_ambiguity_lower"],"all_ambiguity_upper":rq1["all_ambiguity_upper"]}
    removal_only=yes & (e.test_removed=="YES").to_numpy() & (e.test_added=="NO").to_numpy() & (e.test_modified=="NO").to_numpy()
    sans=det &~removal_only
    sensitivity["deletion_only_events"]=int(removal_only.sum())
    sensitivity["deletion_only_weighted_total"]=float(w[removal_only].sum())
    sensitivity["excluding_deletion_only_rate"] = float(w[yes&~removal_only].sum()/w[sans].sum())
    # Removing deletion-only events from the denominator changes the target, as a robustness check.

    # Keep full tested counts and denominators distinct; do not overstate test coverage.
    sensitivity["one_per_pr_is_not_main_estimand"]="Extra random thinning of sampled events with inverse selection correction; robustness only"
    # Validate group B PR labels and estimate the two-phase weighted quantities descriptively.
    tests=(g[["tool_change","workflow_change","runtime_prompt_change"]]=="YES").any(axis=1)
    assert bool(((g.any_harness_change=="YES")==tests).all())
    flagged=g.loc[g.detector_flagged=="YES"];unflag=g.loc[g.detector_flagged=="NO"]
    flag_true=flagged.loc[flagged.any_harness_change=="YES"]
    unflag_true=unflag.loc[unflag.any_harness_change=="YES"]
    Tf=float(flag_true.weight.sum());Tu=float(unflag_true.weight.sum());
    det_b={"n_flagged":len(flagged),"n_unflagged":len(unflag),"n_flagged_harness_present":len(flag_true),"n_unflagged_missed":len(unflag_true),"weighted_flagged_total_est":float(flagged.weight.sum()),"weighted_unflagged_total":float(unflag.weight.sum()),"weighted_flagged_true_est":Tf,"weighted_unflagged_true_est":Tu,"precision_ratio":Tf/float(flagged.weight.sum()),"missed_fraction_unflagged":Tu/float(unflag.weight.sum()),"recall_Horvitz_Thompson_totals":Tf/(Tf+Tu),"confidence_intervals_status":"NOT FINAL: two-phase flagged and layered unflagged sampling require design-aware variance estimation","flagged_sampling_remarks":"Do not treat sample flags 46/60 as population precision; uncertainty must incorporate both S and B selection."}
    # Validate source of human-reference event labels and conditional agreement.
    sub=e.loc[e.in_group_b=="YES"].copy();assert len(sub)==71
    group_b_agree={"event_overlap":len(sub),"label_source_counts":sub.human_label_source.value_counts().to_dict(),"qualification":cohen_kappa(sub.human_behavior_changed,sub.behavior_changed)}
    eligible=sub.loc[(sub.human_behavior_changed=="YES")&(sub.behavior_changed=="YES") &sub.human_test_correspondence.isin(["YES","NO"]) &sub.test_correspondence.isin(["YES","NO"])].copy()
    group_b_agree["test_correspondence_conditional"]=cohen_kappa(eligible.human_test_correspondence,eligible.test_correspondence)
    per_harness={}
    for typ in TYPES:
        d=sub[sub.harness_type==typ];per_harness[typ]=cohen_kappa(d.human_behavior_changed,d.behavior_changed)
    group_b_agree["qualification_per_candidate_type"]=per_harness

    metadata={"events_file":str(Path(args.events).resolve()),"events_sha256":sha256(args.events),"group_b_file":str(Path(args.group_b).resolve()),"group_b_sha256":sha256(args.group_b),"analysis_seed":SEED,"bootstrap_replicates":args.replicates,"python":platform.python_version(),"numpy":np.__version__,"pandas":pd.__version__,"scipy":__import__("scipy").__version__,"statsmodels":statsmodels.__version__,"estimator":"weighted Hájek ratio estimates", "primary_intervals":"stratified Taylor linearization for event-level SRS without replacement (finite-population corrections)", "robustness_intervals":"exploratory within-stratum-normalized exponential PR multiplier with sqrt(1-f_h) finite-population shrinkage; NOT exact event-SRS design-based CIs", "regression":"weighted logistic GEE independence-working with PR-cluster sandwich; repository fixed effects; 2-sided Holm-adjusted contrasts"}

    payload={"metadata":metadata,"checks":checks,"rq1":rq1,"rq2":rq2.to_dict(orient="records"),"rq2_repositories":repo_rq2.to_dict(orient="records"),"rq2_pair_differences":diffs,"rq2_regression":reg,"rq3":rq3.to_dict(orient="records"),"rq3_operation_combinations":operation_combo.to_dict(orient="records"),"sensitivity":sensitivity,"group_b_detector":det_b,"group_b_agreement":group_b_agree}
    (dest/"results.json").write_text(json.dumps(payload,indent=2,default=finite_number),encoding="utf-8")
    pd.DataFrame([{"measure":"RQ1 overall","estimate":rq1["weighted_rate"],"ci_low":rq1["primary_ci_95"][0],"ci_high":rq1["primary_ci_95"][1],"n":rq1["determinate"]}]).to_csv(dest/"rq1.csv",index=False)
    rq2.to_csv(dest/"rq2_rates.csv",index=False);repo_rq2.to_csv(dest/"rq2_by_repository.csv",index=False);rq3.to_csv(dest/"rq3_operations.csv",index=False);operation_combo.to_csv(dest/"rq3_operation_combinations.csv",index=False);pd.DataFrame(diffs).to_csv(dest/"rq2_differences.csv",index=False);pd.DataFrame(reg["contrasts"]).to_csv(dest/"rq2_regression_contrasts.csv",index=False);st.to_csv(dest/"sampling_strata_audit.csv")

    # All published plots show the APPROVED PRIMARY Taylor intervals, not the
    # separate PR-bootstrap robustness intervals.
    plt.rcParams.update({"font.size":10,"figure.dpi":130})
    fig,ax=plt.subplots(figsize=(7,4.4));x=np.arange(len(rq2));rates=rq2.rate_weighted.to_numpy()*100
    ax.bar(x,rates);ax.errorbar(x,rates,yerr=np.stack([(rq2.rate_weighted-rq2.event_SRS_ci_low).to_numpy()*100,(rq2.event_SRS_ci_high-rq2.rate_weighted).to_numpy()*100]),fmt="none",capsize=5,color="black")
    ax.set_xticks(x,["Tool","Workflow","Runtime Prompt"]);ax.set_ylim(0,110);ax.set_ylabel("Weighted test correspondence (%)");ax.set_title("RQ2 — Test correspondence by harness type");fig.tight_layout();fig.savefig(dest/"rq2_rates.png",bbox_inches="tight");plt.close(fig)
    fig,ax=plt.subplots(figsize=(8.4,4.6));piv=repo_rq2.pivot(index="repository",columns="harness_type",values="rate_weighted").reindex(columns=TYPES)
    xv=np.arange(len(piv));width=.24
    for j,c in enumerate(TYPES):ax.bar(xv+(j-1)*width,piv[c].to_numpy()*100,width,label=c.title().replace("_"," "))
    ax.set_xticks(xv,["DeepAgents" if "deepagents" in x else "Qwen Code" if "QwenLM" in x else "CrewAI" if "crewAI" in x else "OpenHands SDK" for x in piv.index]);ax.set_ylim(0,108);ax.set_ylabel("Weighted test correspondence (%)");ax.legend(ncol=3,loc="upper center",bbox_to_anchor=(.5,-.11));ax.set_title("RQ2 — Repository-by-type correspondence");fig.tight_layout();fig.savefig(dest/"rq2_by_repository.png",bbox_inches="tight");plt.close(fig)
    fig,ax=plt.subplots(figsize=(7,4.2));v=rq3.rate_weighted.to_numpy()*100;x=np.arange(3)
    ax.bar(x,v);ax.errorbar(x,v,yerr=np.stack([(rq3.rate_weighted-rq3.event_SRS_ci_low).to_numpy()*100,(rq3.event_SRS_ci_high-rq3.rate_weighted).to_numpy()*100]),fmt="none",capsize=5,color="black")
    ax.set_xticks(x,["Added","Modified","Removed"]);ax.set_ylim(0,110);ax.set_ylabel("Weighted share of corresponding-test events (%)");ax.set_title("RQ3 — Test operations (categories overlap)");fig.tight_layout();fig.savefig(dest/"rq3_operations.png",bbox_inches="tight");plt.close(fig)

    print(json.dumps({"checks_passed":all(checks.values()),"rq1":rq1,"rq2":results,"rq2_regression_contrasts":reg["contrasts"],"rq3":rq3.to_dict(orient="records"),"sensitivity":sensitivity,"group_b_detector":det_b,"group_b_agreement":{k:v for k,v in group_b_agree.items() if k!="qualification_per_candidate_type"}},indent=2,default=finite_number))

if __name__ == "__main__":
    main()
