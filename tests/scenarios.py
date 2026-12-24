"""Deterministic input and scripted responses for model and sandbox tests."""

from inspect import getsource

import numpy as np
import pandas as pd

from lab.agent import Agent, Settings
from lab.desktop import Bridge, DesktopBridge


def make_trials(root):
    data = root / "data"
    data.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)
    trials = []
    for i in range(1, 49):
        base = rng.normal(570, 52)
        cue = rng.normal(-32, 24)
        for cond in ["无提示", "有提示"]:
            for j in range(1, 101):
                rt = rng.normal(base + (cue if cond == "有提示" else 0), 85)
                if rng.random() < 0.025:
                    rt += rng.exponential(850)
                trials.append([f"S{i:02}", cond, j, int(rng.random() > 0.065), round(rt, 1)])
    pd.DataFrame(trials, columns=["subject", "condition", "trial", "correct", "rt_ms"]).to_csv(
        data / "01_注意力实验.csv", index=False
    )


def scripted_client(root):
    agent = Agent(Settings(root))
    agent.cfg.v.update(enabled=True, model="test-double")
    agent.ask = respond
    return agent


def scripted_bridge(root, *, desktop=False):
    agent = scripted_client(root)
    bridge = DesktopBridge(agent.cfg) if desktop else Bridge(agent.cfg)
    bridge._agent = agent
    return bridge


def local_plan(ctx, question, request):
    cols = ctx["datasets"][0]["columns"]
    parts = []

    def add(kind, title, preview=None, **args):
        parts.append(
            dict(
                title=title,
                detail=title,
                why="验证计算",
                preview=preview or {"op": "custom"},
                operations=[dict(title=title, kind=kind, **args)],
            )
        )

    if "rt_ms" in cols:
        slow = "1500" in request and "超过" in request
        if not slow or "正确" in request:
            add("eq", "筛选正确试次", dict(op="eq", field="correct", value=1))
        if slow:
            add("slow", "检查慢反应")
        else:
            if "剔除极端" in request and "不剔除" not in request:
                add("range", "剔除极端值", dict(op="range", field="rt_ms", min=200, max=1500))
            median = "中位数" in request
            agg = "median" if median else "mean"
            add(
                agg,
                "按被试和条件取" + ("中位数" if median else "均值"),
                dict(
                    op="pivot",
                    field="rt_ms",
                    aggregation=agg,
                    index="subject",
                    columns="condition",
                    levels=["无提示", "有提示"],
                    difference="差值",
                    row_count="保留试次",
                ),
            )
            if "别的方法" in request:
                add("wilcoxon", "Wilcoxon 秩检验")
            else:
                add("ttest", "配对样本 t 检验")
    elif "q3" in cols:
        done = {o["title"] for o in ctx["datasets"][0].get("completed", [])}
        alpha = "信度" in request or bool(done)
        if "反向计分" not in done:
            add("reverse", "反向计分")
        if alpha:
            add("alpha", "计算信度")
        else:
            parts[0]["operations"].append(dict(kind="score", title="计算量表总分"))
            parts[0]["title"] = "反向计分与总分"
            add("survey", "量表信度与相关")
    elif "close" in cols:
        add("sort_price", "按交易日期排序")
        add("returns", "计算日收益率")
        days = 10 if "10" in request else 20
        add("market", f"{days} 日均线", window=days)
    else:
        add("sort_events", "按用户和时间排序")
        name = "funnel" if "漏斗" in request else "retention" if "留存" in request else "event"
        add(name, name)
    proposal = dict(
        name=parts[-1]["title"], cleaning=parts[0]["title"], focus="测试", summary=question
    )
    old = ctx.get("completed") or ctx.get("reusable", [])
    while old and len(parts) > 1 and parts[0]["operations"][0]["title"] == old[0]["title"]:
        if "op_id" in old[0]:
            proposal["through"] = old[0]["op_id"]
        old = old[1:]
        parts[0]["operations"].pop(0)
        if not parts[0]["operations"]:
            parts = parts[1:]
    return {**proposal, "steps": parts}


def probe_reply(data):
    field = next(iter(data["datasets"][0]["columns"]))
    return {
        "measures": [
            {"key": "m1", "table": 0, "label": "首列非空数", "fields": [field], "unit": "行"}
        ],
        "code": "metrics['m1']=int(tables[0].iloc[:,0].notna().sum())",
    }


def respond(instruction, data):
    if "编写本地探索脚本" in instruction:
        return probe_reply(data)
    if "绘图脚本" in instruction and "series" in data:
        return dict(
            source="chart('反应时间分布', [dict(s, type='violin') for s in traces], layout)"
        )
    if "设计一个" in instruction:
        return dict(plan=local_plan(data["context"], data["question"], data["request"]))
    if "Python 主体" in instruction:
        parts = [op for s in data["approved"]["steps"] for op in s["operations"]]
        return dict(
            blocks=[
                dict(op_id=op["op_id"], source=source_block(part))
                for op, part in zip(data["ordered_ops"], parts, strict=True)
            ]
        )
    if "items" in instruction:
        items = [
            dict(question="提示是否缩短了反应时间？", fields="test", reason="test", expected="test")
        ]
        if "正确率" in data.get("direction", ""):
            items.append(dict(question="正确率在各组间有何差异？"))
        return dict(items=items)
    if "追问分类" in instruction:
        ctx = data["context"]
        text = data["text"]
        ops = ctx["evidence"][0]["operations"]
        ids = [o["op_id"] for o in ops]
        intent = "explain"
        args = {}
        if "保存" in text:
            intent = "save"
        elif "拆" in text or "合并" in text:
            intent = "merge" if "合并" in text else "split"
            args["op_ids"] = ids[:2]
        elif "反向" in text or "别的方法" in text:
            intent = "branch"
            if "反向" in text:
                args["through"] = ids[0]
        elif "影响" in text:
            args["references"] = [dict(run_id=v) for v in ctx["dependent_runs"]]
        return dict(intent=intent, answer="测试答复", **args)
    return dict(interpretation="测试解读", next=[])


def paired_table(df, kind):
    wide = (
        df.pivot_table(index="subject", columns="condition", values="rt_ms", aggfunc=kind)
        .dropna()
        .reset_index()
    )
    wide["差值"] = wide["有提示"] - wide["无提示"]
    wide["保留试次"] = len(df)
    return wide


def source_block(op):
    """The same block runs on a fresh input or a verified upstream table."""
    kind = op["kind"]
    df = "df=tables[0].copy()\n"
    if kind == "alpha":
        return (
            df
            + """
q=df[['q1','q2','q3','q4','q5']]
metrics['Cronbach α']=5/4*(1-q.var().sum()/q.sum(axis=1).var())
answer=f"五题的内部一致性系数为 {metrics['Cronbach α']:.3f}。"
"""
        )
    if kind == "slow":
        return (
            df
            + """
metrics["慢反应次数"]=int((df.rt_ms>1500).sum())
answer=f"共有 {metrics['慢反应次数']} 次反应超过 1,500 毫秒。"
"""
        )
    if kind == "eq":
        return df + "checkpoint(df.loc[df.correct==1].copy())"
    if kind == "range":
        return df + "checkpoint(df.loc[df.rt_ms.between(200,1500)].copy())"
    if kind in ("mean", "median"):
        return df + getsource(paired_table) + f"\ncheckpoint(paired_table(df, {kind!r}))"
    if kind in ("ttest", "wilcoxon"):
        return (
            df
            + """
from scipy import stats
wide=df.set_index('subject')
kept=int(wide.pop('保留试次').iloc[0]) if len(wide) else 0
delta = wide['有提示']-wide['无提示']
n = len(delta)
if n < 2: raise ValueError('有效配对人数不足')
t, p = stats.wilcoxon(delta) if RANK else stats.ttest_1samp(delta, 0)
metrics.update({'配对人数':n, '保留试次':kept,'平均差值 (ms)':delta.mean(),
                'W' if RANK else 't':t, 'p 值':p,'Cohen dz':delta.mean()/delta.std()})
if not RANK:
    margin = stats.t.ppf(.975,n-1)*stats.sem(delta)
    metrics.update({'95% 下限 (ms)':delta.mean()-margin,'95% 上限 (ms)':delta.mean()+margin})
wide['差值']=delta
table('被试配对数据',wide.reset_index())
chart('两种条件下的反应时间（毫秒）',[dict(type='box',name=c,y=wide[c].tolist()) for c in ['无提示','有提示']])
answer=f"这 {n} 名被试在有提示时，平均反应时间比无提示时{'短' if delta.mean()<0 else '长'} {abs(delta.mean()):.2f} 毫秒。" + ('秩检验关注差值分布。' if RANK else f'差值的 95% 置信区间为 {delta.mean()-margin:.2f} 到 {delta.mean()+margin:.2f} 毫秒。')
checks.append(f'有效配对 {n} 人，保留 {kept} 条试次。请检查差值异常点和未配对的记录。')
""".replace("RANK", str(kind == "wilcoxon"))
        )
    if kind == "reverse":
        return (
            df
            + """
df=df.dropna(subset=['q1','q2','q3','q4','q5','wellbeing']).copy()
df['q3']=6-df.q3
checkpoint(df)
"""
        )
    if kind == "score":
        return (
            df
            + """
df['量表均分']=df[['q1','q2','q3','q4','q5']].mean(axis=1)
df['量表总分']=df['量表均分']*5
checkpoint(df)
"""
        )
    if kind == "survey":
        return (
            df
            + """
from scipy.stats import pearsonr
cols=['q1','q2','q3','q4','q5']
q=df[cols]
alpha=5/4*(1-q.var().sum()/q.sum(axis=1).var())
r,p=pearsonr(df['量表均分'],df.wellbeing)
metrics.update({'完整问卷':len(df),'Cronbach α':alpha,'Pearson r':r,'p 值':p})
chart('量表均分与幸福感',[dict(type='scatter',mode='markers',x=df['量表均分'].tolist(),y=df.wellbeing.tolist(),name='问卷')])
table('计分明细',df)
answer=f'反向计分后的内部一致性系数为 {alpha:.3f}，与幸福感的相关系数为 {r:.3f}。'
"""
        )
    if kind == "sort_price":
        return (
            df
            + """
df=df[df.close>0].sort_values('date').copy()
checkpoint(df)"""
        )
    if kind == "returns":
        return df + "df['收益率']=df.close.pct_change()\ncheckpoint(df)"
    if kind == "market":
        return (
            df
            + """df['20 日均线']=df.close.rolling(20).mean()
metrics.update({'交易日':len(df),'累计收益 (%)':100*(df.close.iloc[-1]/df.close.iloc[0]-1),'日波动率 (%)':100*df['收益率'].std()})
chart('收盘价与移动平均',[dict(type='scatter',mode='lines',x=df.date.astype(str).tolist(),y=df[c].tolist(),name=c) for c in ['close','20 日均线']])
table('交易日序列',df)
answer='观察期内模拟收盘价的变化见累计收益，波动率按日收益率的样本标准差计算。'
""".replace("20", str(op["window"]))
        )
    if kind == "sort_events":
        return (
            df
            + """
df['time']=pd.to_datetime(df.time)
df=df.sort_values('time')
checkpoint(df)"""
        )
    if kind == "retention":
        return (
            df
            + """
visits=df[df.event=='访问'].copy()
visits['日期']=visits.time.dt.normalize()
visits['首次']=visits.groupby('user_id')['日期'].transform('min')
total=visits.user_id.nunique()
returned=visits.loc[(visits['日期']-visits['首次']).dt.days==1,'user_id'].nunique()
metrics.update({'访问人数':total,'次日回访':returned,'次日留存 (%)':100*returned/total})
answer=f'{total} 位首次访问者中，{returned} 位在次日再次访问。'
"""
        )
    if kind == "funnel":
        return (
            df
            + """
visit=df.loc[df.event=='访问'].groupby('user_id').time.min()
signup=df[(df.event=='注册') & (df.time>=df.user_id.map(visit))].groupby('user_id').time.min()
paid=df[(df.event=='付费') & (df.time>=df.user_id.map(signup))].user_id.nunique()
metrics.update({'访问人数':len(visit),'注册人数':len(signup),'付费人数':paid})
chart('有序转化漏斗',[dict(type='bar',name='人数',x=['访问','注册','付费'],y=list(metrics.values()))])
answer=f'共 {len(visit)} 位访问者，{len(signup)} 位随后注册，{paid} 位完成付费。'
"""
        )
    if kind == "event":
        return (
            df
            + """
rows=[]
for user,g in df.groupby('user_id'):
    visits=g.loc[g.event=='访问','time']
    if visits.empty: continue
    first=visits.min()
    signup=g.loc[(g.event=='注册')&(g.time>=first),'time'].min()
    paid=((g.event=='付费')&(g.time>=signup)).any()
    retained=((visits.dt.normalize()-first.normalize()).dt.days==1).any()
    rows.append([user,pd.notna(signup),paid,retained])
f=pd.DataFrame(rows,columns=['用户','注册','付费','次日访问'])
metrics.update({'访问人数':len(f),'注册人数':f['注册'].sum(),'付费人数':f['付费'].sum(),'次日留存 (%)':100*f['次日访问'].mean()})
chart('转化漏斗 · 去重用户',[dict(type='bar',name='人数',x=['访问','注册','付费'],y=list(metrics.values())[:3])])
table('用户事件汇总',f)
answer='按首次访问后依次注册和付费统计转化，次日以自然日计算。'
"""
        )

    raise AssertionError(kind)
