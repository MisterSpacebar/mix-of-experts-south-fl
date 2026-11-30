"""Environment screening and station-local residual experiments; no causal inference."""
from math import sqrt,isfinite
from statistics import mean
from collections import defaultdict
from .fcm_model import ALPHAS,build_pairs,solve
from .residual_fcm import GRID

def environment(row):
    """Explicit source types take precedence; names only supply provisional hints."""
    kind=str(row.get("location_type","")).strip().casefold()
    name=str(row.get("site_name","")).strip().casefold()
    if kind in ("gw","groundwater","groundwater well","well"):
        return "groundwater","source_type"
    if kind in ("st-ca","canal","ditch","canal/ditch"):
        return "canal","source_type"
    if kind in ("es","estuary","estuarine"):
        return "estuary","source_type"
    if kind in ("oc","ocean","marine"):
        return "marine","source_type"
    if kind in ("st","stream","river","surface water","surface_water"):
        return ("canal" if "canal" in name else "surface_water"),("name_hint" if "canal" in name else "source_type")
    import re
    if re.match(r"^g\s*-\s*\d",name):
        return "groundwater","name_hint"
    if "canal" in name or "creek" in name:
        return "canal","name_hint"
    return "unknown","unclassified"

def placement(value):
    value=str(value or "").strip().casefold()
    return value if value else "unspecified"

def scope(row,positions):
    env,evidence=environment(row)
    a,b=(placement(positions.get(c,"")) for c in ("salinity","water_temperature"))
    return dict(environment=env,environment_evidence=evidence,salinity_position=a,
                temperature_position=b,placement_compatible=a==b and a!="unspecified",
                pool_key=env+":"+a if evidence=="source_type" and a==b and a in ("top","lower","near bottom","bottom","near surface","surface") else "",
                exact_depth_verified=False)

def correlation(a,b):
    ma,mb=mean(a),mean(b)
    aa=sum((v-ma)**2 for v in a); bb=sum((v-mb)**2 for v in b)
    return sum((x-ma)*(y-mb) for x,y in zip(a,b))/sqrt(aa*bb) if aa>0 and bb>0 else None

def partitions(rows,concepts):
    pairs=build_pairs(rows,concepts)
    n=len(pairs); t=int(n*.6); v=int(n*.2)
    if n<79 or t<35 or v<15 or n-t-v<15:
        raise ValueError("insufficient observed chronological pairs")
    return pairs[:t],pairs[t:t+v],pairs[t+v:]

def fit(train,val,concepts,remove_conductance=False,bounded=True):
    """Train-only feature screening, per-target residual RMS; zero variance falls back."""
    if not train or not val or train[-1][0]>=val[0][0]:
        raise ValueError("invalid chronological split")
    n=len(concepts)
    mu=[mean(x[j] for _,x,y in train) for j in range(n)]
    sd=[sqrt(mean((x[j]-mu[j])**2 for _,x,y in train)) for j in range(n)]
    delta=[sqrt(mean((y[j]-x[j])**2 for _,x,y in train)) for j in range(n)]
    active=[j for j in range(n) if sd[j]>1e-10 and not
            (remove_conductance and concepts[j]=="specific_conductance" and "salinity" in concepts)]
    target=[j for j in range(n) if sd[j]>1e-10 and delta[j]>1e-10]
    def phi(x):
        return [1.]+[(x[j]-mu[j])/sd[j] for j in active]
    xx=[phi(x) for _,x,y in train]; dim=len(active)+1
    gram=[[sum(x[i]*x[k] for x in xx) for k in range(dim)] for i in range(dim)]
    best=None
    for alpha in ALPHAS:
        mat=[r[:] for r in gram]
        for i in range(1,dim): mat[i][i]+=alpha
        weights={}
        for j in target:
            w=solve(mat,[sum(z[i]*(y[j]-x[j])/delta[j] for z,(_,x,y) in zip(xx,train)) for i in range(dim)])
            weights[str(j)]=[w[0]]+[max(-1.,min(1.,v)) for v in w[1:]] if bounded else w
        model=dict(concepts=list(concepts),means=mu,scales=sd,delta_scales=delta,active=active,
                   targets=target,weights=weights,alpha=alpha,bounded=bounded,
                   train_end=train[-1][0],validation_end=val[-1][0],
                   train_pairs=len(train),validation_pairs=len(val))
        loss=mean([mean(abs(predict(model,x)[j]-y[j])/delta[j] for _,x,y in val) for j in target]) if target else 0.
        if best is None or (loss,alpha)<best[0]:
            best=((loss,alpha),model)
    m=best[1]
    m["persistence_weights"]=[]
    pv=[(x,y,predict(m,x)) for _,x,y in val]
    for j in range(n):
        # Grid is regional expert weight; ties prefer pure persistence.
        w=min(GRID,key=lambda w:(mean(abs((1-w)*x[j]+w*p[j]-y[j]) for x,y,p in pv),w))
        m["persistence_weights"].append(1-w)
    return m

def predict(m,x,blend=False):
    z=[1.]+[(x[j]-m["means"][j])/m["scales"][j] for j in m["active"]]
    p=list(x)
    for j in m["targets"]:
        d=sum(a*b for a,b in zip(z,m["weights"][str(j)]))
        if m["bounded"]: d=max(-3.,min(3.,d))
        p[j]+=d*m["delta_scales"][j]
    if blend:
        p=[w*a+(1-w)*b for a,b,w in zip(x,p,m["persistence_weights"])]
    return p

def ablate(model,x):
    mu,sd=model["normalization_mean"],model["normalization_scale"]
    z=[(v-m)/s for v,m,s in zip(x,mu,sd)]
    raw=[b+sum(z[i]*model["matrix_source_to_target"][i][j] for i in range(len(z)))
         for j,b in enumerate(model["intercepts"])]
    return ([m+s*max(-3.,min(3.,v)) for m,s,v in zip(mu,sd,raw)],
            [m+s*v for m,s,v in zip(mu,sd,raw)])

def experiment(rows,concepts,original=None):
    tr,va,te=partitions(rows,concepts)
    models={k:fit(tr,va,concepts,remove_conductance=(k=="residual_no_conductance"),bounded=k!="residual_unbounded")
            for k in ("residual_bounded","residual_unbounded","residual_no_conductance")}
    predictions=[]
    for day,x,y in te:
        p={"persistence":x,**{k:predict(m,x) for k,m in models.items()},
           "residual_blend":predict(models["residual_bounded"],x,True)}
        if original is not None:
            p["original_fcm"],p["activation_ablation"]=ablate(original,x)
        for k,v in p.items():
            for j,c in enumerate(concepts):
                predictions.append(dict(date=day,concept=c,model=k,actual=y[j],previous=x[j],prediction=v[j]))
    redundancy=None
    if "salinity" in concepts and "specific_conductance" in concepts:
        a,b=map(concepts.index,("salinity","specific_conductance"))
        redundancy=correlation([x[a] for _,x,y in tr],[x[b] for _,x,y in tr])
    return models,predictions,redundancy
