"""Deterministic numeric subset for model-authored, row-wise experiments.

Only interpret validated nodes, including inactive branches. Never compile or
execute supplied text. All arithmetic is bounded, finite and scalar.
"""
import ast
import math
import operator
import re

BINARY={ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul,
        ast.Div:operator.truediv, ast.Pow:math.pow}
COMPARE={ast.Lt:operator.lt, ast.Gt:operator.gt, ast.LtE:operator.le,
         ast.GtE:operator.ge, ast.Eq:operator.eq, ast.NotEq:operator.ne}
FUNCS={"sqrt":math.sqrt,"abs":abs,"log":math.log,"exp":math.exp,"min":min,"max":max}


def check(ok, problem):
    if not ok:
        raise ValueError("实验代码："+problem)


def scalar(value):
    check(type(value) in (int,float) and abs(value)<=1e100,"需要有限数值，绝对值不超过 1e100")
    return float(value)


def prepare(program,columns):
    check(isinstance(program,dict) and set(program)-{"sweep"}=={"code","tests","method"},"请提供 code、tests 和 method")
    sweep=program.get("sweep")
    if "sweep" in program:
        check(isinstance(sweep,dict) and set(sweep)=={"baseline","levels"},"请声明基准和模拟水平")
        scalar(sweep["baseline"])
        levels=sweep["levels"]
        check(isinstance(levels,list) and 2<=len(levels)<=32 and
              all(scalar(a)<scalar(b) for a,b in zip(levels,levels[1:])),"模拟水平须严格递增，共 2–32 档")
    code,tests,method=(program[k] for k in ("code","tests","method"))
    check(isinstance(method,str) and 5<=len(method.strip())<=240 and method.isprintable()
          and not any(k in method for k in ("[[","[@","$","\\")),"请说明变换原理和指标含义")
    check(isinstance(code,str) and 1<=len(code)<=1200 and all(c.isprintable() or c=="\n" for c in code),
          "代码须为 1–1200 个可打印字符或换行")
    try:
        tree=ast.parse(code)
    except (SyntaxError,ValueError,RecursionError,OverflowError) as exc:
        raise ValueError("实验代码语法错误") from exc
    check(1<=len(tree.body)<=12 and len(list(ast.walk(tree)))<=160,"最多 12 条赋值和 160 个语法节点")
    bound={"x","z"} if sweep else {"x"}
    required=set()
    dependencies={name:{name} for name in bound}
    steps=[]

    def parse(node,depth=0):
        check(depth<=12,"表达式嵌套过深")
        def child(n):
            return parse(n,depth+1)
        if isinstance(node,ast.Constant):
            value=scalar(node.value)
            return lambda env,row:value
        if isinstance(node,ast.Name):
            check(node.id in bound,"变量未定义")
            return lambda env,row:env[node.id]
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            f=child(node.operand)
            sign=-1 if isinstance(node.op,ast.USub) else 1
            return lambda env,row:sign*f(env,row)
        if isinstance(node,ast.BinOp) and type(node.op) in BINARY:
            left,right=child(node.left),child(node.right)
            op=BINARY[type(node.op)]
            return lambda env,row:scalar(op(left(env,row),right(env,row)))
        if isinstance(node,ast.IfExp):
            c=node.test
            check(isinstance(c,ast.Compare) and len(c.ops)==1 and type(c.ops[0]) in COMPARE,
                  "条件只能比较两个数")
            cmp=COMPARE[type(c.ops[0])]
            a,b,yes,no=map(child,(c.left,c.comparators[0],node.body,node.orelse))
            return lambda env,row:(yes if cmp(a(env,row),b(env,row)) else no)(env,row)
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
            name=node.func.id
            if name=="col":
                check(len(node.args)==1 and isinstance(node.args[0],ast.Constant)
                      and isinstance(node.args[0].value,str) and node.args[0].value in columns,
                      "col 只可引用允许的数值列")
                key=node.args[0].value
                required.add(key)
                return lambda env,row:row[key]
            check(name in FUNCS and len(node.args)==(2 if name in ("min","max") else 1),
                  "函数或参数数量不在许可范围内")
            args=list(map(child,node.args))
            return lambda env,row:scalar(FUNCS[name](*(f(env,row) for f in args)))
        raise ValueError("实验代码含未许可语法，请使用数值赋值和条件表达式")

    for i,stmt in enumerate(tree.body):
        check(isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name),
              "只允许简单变量赋值")
        name=stmt.targets[0].id
        check(re.fullmatch("[a-z][a-z0-9_]{0,30}",name) and name not in bound|set(FUNCS)|{"col"}
              and (name=="result")== (i==len(tree.body)-1),"变量不能重复，最后一行必须给 result 赋值")
        steps.append((name,parse(stmt.value)))
        dependencies[name]=set().union(*(dependencies.get(n.id,set()) for n in ast.walk(stmt.value)
                                          if isinstance(n,ast.Name)))
        bound.add(name)
    check(dependencies["result"]==dependencies["x"]|({"z"} if sweep else set()),
          "result 必须使用原指标 x，模拟时还要使用扰动值 z")

    def run(x,row,z=None):
        env={"x":scalar(x)}
        if sweep:
            env["z"]=scalar(z)
        try:
            for name,fn in steps:
                env[name]=fn(env,row)
        except (ArithmeticError,ValueError) as exc:
            raise ValueError("实验代码数值异常，请检查除数、定义域和取值范围") from exc
        return env["result"]

    check(isinstance(tests,list) and 2<=len(tests)<=5,"需要 2–5 个独立计算的自测样例")
    expected=set()
    for i,test in enumerate(tests,1):
        fields={"x","cols","expected"}|({"z"} if sweep else set())
        check(isinstance(test,dict) and set(test)==fields and
              isinstance(test["cols"],dict) and set(test["cols"])==required,"自测列与 col 引用不一致")
        target=scalar(test["expected"])
        value=run(test["x"],{k:scalar(v) for k,v in test["cols"].items()},test.get("z"))
        check(math.isclose(value,target,rel_tol=1e-8,abs_tol=1e-10),f"第 {i} 个自测结果不符")
        expected.add(target)
    check(len(expected)>1,"至少需要两个不同的预期结果")
    return run,sorted(required)
