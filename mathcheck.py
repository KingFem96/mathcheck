"""mathcheck - solve linear equations step by step, and check someone's working.

Give it an equation and it shows every step to the answer. Give it a list of
worked steps and it finds the first line where the maths goes wrong, and makes
a guess at *why* (sign error, only one side divided, and so on).

Uses only the Python standard library. All arithmetic is exact (fractions,
never floating point), so 1/3 stays 1/3.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path


class MathError(ValueError):
    """Raised for input that can't be read as a linear equation."""


# ---------------------------------------------------------------------------
# Linear expressions: everything is stored as  coef * x + const
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Linear:
    coef: Fraction = Fraction(0)
    const: Fraction = Fraction(0)

    def __add__(self, other: Linear) -> Linear:
        return Linear(self.coef + other.coef, self.const + other.const)

    def __sub__(self, other: Linear) -> Linear:
        return Linear(self.coef - other.coef, self.const - other.const)

    def __neg__(self) -> Linear:
        return Linear(-self.coef, -self.const)

    def __mul__(self, other: Linear) -> Linear:
        if self.coef and other.coef:
            raise MathError("only linear equations are supported (the variable is multiplied by itself)")
        # (a x + b)(c x + d) where a*c == 0  ->  (a d + b c) x + b d
        return Linear(self.coef * other.const + other.coef * self.const, self.const * other.const)

    def __truediv__(self, other: Linear) -> Linear:
        if other.coef:
            raise MathError("dividing by something that contains the variable isn't supported")
        if other.const == 0:
            raise MathError("division by zero")
        return Linear(self.coef / other.const, self.const / other.const)

    def scale(self, k: Fraction) -> Linear:
        return Linear(self.coef * k, self.const * k)

    def at(self, value: Fraction) -> Fraction:
        return self.coef * value + self.const


def fmt(n: Fraction) -> str:
    """7 -> '7', 7/2 -> '7/2'."""
    return str(n.numerator) if n.denominator == 1 else f"{n.numerator}/{n.denominator}"


def format_linear(e: Linear, var: str = "x") -> str:
    """Linear(2, -3) -> '2x - 3'."""
    if e.coef == 0:
        return fmt(e.const)
    c = e.coef
    if c == 1:
        out = var
    elif c == -1:
        out = f"-{var}"
    elif c.denominator == 1:
        out = f"{fmt(c)}{var}"
    elif c < 0:
        out = f"-({fmt(-c)}){var}"
    else:
        out = f"({fmt(c)}){var}"
    if e.const > 0:
        out += f" + {fmt(e.const)}"
    elif e.const < 0:
        out += f" - {fmt(-e.const)}"
    return out


# ---------------------------------------------------------------------------
# Parsing: a small recursive-descent parser
#   expr    := term (('+' | '-') term)*
#   term    := unary (('*' | '/') unary | implicit-multiply unary)*
#   unary   := ('+' | '-') unary | primary
#   primary := number | variable | '(' expr ')'
# ---------------------------------------------------------------------------

_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?|\.\d+)|([A-Za-z])|(\S))")
_LOOKALIKES = {"−": "-", "–": "-", "×": "*", "÷": "/"}


def tokenize(text: str) -> list[tuple[str, object]]:
    for old, new in _LOOKALIKES.items():
        text = text.replace(old, new)
    text = text.strip()
    tokens: list[tuple[str, object]] = []
    pos = 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        number, var, symbol = m.groups()
        if number:
            tokens.append(("num", Fraction(number)))
        elif var:
            tokens.append(("var", var))
        elif symbol == "^":
            raise MathError("powers like x^2 aren't supported - only linear equations")
        elif symbol in ("+", "-", "*", "/", "(", ")"):
            tokens.append(("op", symbol))
        else:
            raise MathError(f"don't know what to do with '{symbol}'")
        pos = m.end()
    return tokens


class _Parser:
    def __init__(self, text: str, var: str | None = None):
        self.tokens = tokenize(text)
        self.pos = 0
        self.var = var

    def peek(self) -> tuple[str | None, object]:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else (None, None)

    def take(self) -> tuple[str | None, object]:
        tok = self.peek()
        self.pos += 1
        return tok

    def parse(self) -> Linear:
        if not self.tokens:
            raise MathError("one side of the equation is empty")
        result = self.expr()
        if self.pos < len(self.tokens):
            raise MathError(f"unexpected '{fmt_token(self.peek())}'")
        return result

    def expr(self) -> Linear:
        left = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            _, op = self.take()
            right = self.term()
            left = left + right if op == "+" else left - right
        return left

    def term(self) -> Linear:
        left = self.unary()
        while True:
            kind, val = self.peek()
            if kind == "op" and val in ("*", "/"):
                self.take()
                right = self.unary()
                left = left * right if val == "*" else left / right
            elif kind == "var" or (kind == "op" and val == "("):
                left = left * self.unary()  # implicit multiplication: 2x, 3(x + 1)
            else:
                return left

    def unary(self) -> Linear:
        kind, val = self.peek()
        if kind == "op" and val in ("+", "-"):
            self.take()
            inner = self.unary()
            return -inner if val == "-" else inner
        return self.primary()

    def primary(self) -> Linear:
        kind, val = self.take()
        if kind == "num":
            return Linear(Fraction(0), val)
        if kind == "var":
            if self.var is None:
                self.var = val
            elif val != self.var:
                raise MathError(f"found two variables ({self.var} and {val}); only one is supported")
            return Linear(Fraction(1), Fraction(0))
        if (kind, val) == ("op", "("):
            inner = self.expr()
            if self.take() != ("op", ")"):
                raise MathError("missing ')'")
            return inner
        if kind is None:
            raise MathError("the expression ends too early")
        raise MathError(f"unexpected '{fmt_token((kind, val))}'")


def fmt_token(tok: tuple[str | None, object]) -> str:
    kind, val = tok
    return fmt(val) if kind == "num" else str(val)


@dataclass(frozen=True)
class Equation:
    left: Linear
    right: Linear
    var: str | None
    text: str


def parse_equation(text: str, var: str | None = None) -> Equation:
    parts = text.split("=")
    if len(parts) != 2:
        raise MathError("an equation needs exactly one '=' sign")
    lp = _Parser(parts[0], var)
    left = lp.parse()
    rp = _Parser(parts[1], lp.var)
    right = rp.parse()
    return Equation(left, right, rp.var, text.strip())


def show(left: Linear, right: Linear, var: str) -> str:
    return f"{format_linear(left, var)} = {format_linear(right, var)}"


# ---------------------------------------------------------------------------
# Solving
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Solution:
    kind: str  # "one", "none" or "all"
    value: Fraction | None = None

    def describe(self, var: str = "x") -> str:
        if self.kind == "one":
            return f"{var} = {fmt(self.value)}"
        if self.kind == "none":
            return "no solution"
        return "every number is a solution"


def solve(eq: Equation) -> Solution:
    a = eq.left.coef - eq.right.coef
    b = eq.right.const - eq.left.const
    if a == 0:
        return Solution("all") if b == 0 else Solution("none")
    return Solution("one", b / a)


@dataclass(frozen=True)
class Step:
    explanation: str
    equation: str


def _move_text(term: Linear, var: str) -> str:
    if term.coef > 0 or term.const > 0:
        return f"Subtract {format_linear(term, var)} from both sides"
    return f"Add {format_linear(-term, var)} to both sides"


def _scale_text(a: Fraction) -> str:
    if a == -1:
        return "Multiply both sides by -1"
    if a.denominator != 1 and abs(a.numerator) == 1:
        return f"Multiply both sides by {fmt(1 / a)}"
    return f"Divide both sides by {fmt(a)}"


def solve_steps(text: str) -> tuple[Equation, list[Step], Solution]:
    eq = parse_equation(text)
    var = eq.var or "x"
    left, right = eq.left, eq.right
    steps = [Step("Start with the equation", eq.text)]

    def add(explanation: str) -> None:
        steps.append(Step(explanation, show(left, right, var)))

    if show(left, right, var).replace(" ", "") != eq.text.replace(" ", ""):
        add("Expand brackets and combine like terms on each side")
    if left.coef == 0 and right.coef != 0:
        left, right = right, left
        add("Swap the sides so the variable is on the left")
    if right.coef:
        term = Linear(right.coef, Fraction(0))
        left, right = left - term, right - term
        add(_move_text(term, var))
    if left.const:
        term = Linear(Fraction(0), left.const)
        left, right = left - term, right - term
        add(_move_text(term, var))

    solution = solve(eq)
    if left.coef == 0:
        if solution.kind == "all":
            add(f"The {var} terms cancel and this is always true, so every number is a solution")
        else:
            add(f"The {var} terms cancel and this is never true, so there is no solution")
    elif left.coef != 1:
        a = left.coef
        left, right = left.scale(1 / a), right.scale(1 / a)
        add(_scale_text(a))
    return eq, steps, solution


def render_solution(text: str) -> str:
    eq, steps, solution = solve_steps(text)
    var = eq.var or "x"
    width = len(str(len(steps)))
    out = [f"Solving: {eq.text}", ""]
    for i, step in enumerate(steps, 1):
        out.append(f"  {i:>{width}}. {step.explanation}")
        out.append(f"  {'':>{width}}    {step.equation}")
    out.append("")
    out.append(f"Answer: {solution.describe(var)}")
    if solution.kind == "one":
        lv, rv = eq.left.at(solution.value), eq.right.at(solution.value)
        verdict = "both sides match" if lv == rv else "MISMATCH"
        out.append(f"Check:  put {var} = {fmt(solution.value)} back in -> "
                   f"left side = {fmt(lv)}, right side = {fmt(rv)} ({verdict})")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Checking someone's working
# ---------------------------------------------------------------------------

def _terms(e: Linear) -> list[Linear]:
    out = []
    if e.coef:
        out.append(Linear(e.coef, Fraction(0)))
    if e.const:
        out.append(Linear(Fraction(0), e.const))
    return out


def _ratio(before: Linear, after: Linear) -> Fraction | None:
    """k such that after == before * k, or None."""
    if before.coef:
        k = after.coef / before.coef
    elif before.const:
        k = after.const / before.const
    else:
        return None
    return k if before.scale(k) == after else None


def _scaled_words(k: Fraction) -> str:
    if k.denominator != 1 and abs(k.numerator) == 1:
        return f"divided by {fmt(1 / k)}"
    return f"multiplied by {fmt(k)}"


def diagnose(prev: Equation, new: Equation, var: str) -> str | None:
    """Best guess at what went wrong between two lines whose answers differ."""
    sides = (("left", prev.left, new.left, "right", prev.right, new.right),
             ("right", prev.right, new.right, "left", prev.left, new.left))

    # Only one side was multiplied / divided.
    for name, before, after, other, other_before, other_after in sides:
        if other_before == other_after and before != after:
            k = _ratio(before, after)
            if k is not None and k != 1:
                return (f"Looks like only the {name} side was {_scaled_words(k)}. "
                        f"Whatever you do to one side, do to the other.")

    # Only one side had something added / taken away.
    for name, before, after, other, other_before, other_after in sides:
        if other_before == other_after and before != after:
            change = after - before
            if change.coef == 0 or change.const == 0:
                verb = "taken away from" if (change.coef < 0 or change.const < 0) else "added to"
                amount = format_linear(-change if verb == "taken away from" else change, var)
                return (f"Looks like {amount} was {verb} the {name} side but not the {other} side. "
                        f"Whatever you do to one side, do to the other.")

    # A term moved across '=' without changing sign.
    diff = (new.left - new.right) - (prev.left - prev.right)
    for term in _terms(prev.left) + _terms(prev.right):
        if diff in (term.scale(2), term.scale(-2)):
            return (f"Looks like a sign error: when {format_linear(term, var)} moves to the other "
                    f"side of the = sign it should become {format_linear(-term, var)}.")

    p, n = solve(prev), solve(new)
    if p.kind == n.kind == "one" and p.value:
        if n.value == -p.value:
            return "Looks like a sign error somewhere in this step (the answer flipped sign)."
        if n.value and n.value == 1 / p.value:
            return "Looks like a division was done upside down (the answer got flipped over)."
    return None


@dataclass
class LineResult:
    number: int
    text: str
    equation: Equation | None = None
    solution: Solution | None = None
    error: str | None = None
    problem: str | None = None


@dataclass
class Report:
    lines: list[LineResult]
    var: str
    true_answer: Solution
    final_answer: Solution
    finished: bool
    problems: int = field(init=False)

    def __post_init__(self) -> None:
        self.problems = sum(1 for r in self.lines if r.error or r.problem)

    @property
    def all_good(self) -> bool:
        return self.problems == 0 and self.finished and self.final_answer == self.true_answer


def _is_finished(eq: Equation) -> bool:
    x = Linear(Fraction(1), Fraction(0))
    if eq.left == x and eq.right.coef == 0:
        return True
    if eq.right == x and eq.left.coef == 0:
        return True
    return eq.left.coef == 0 and eq.right.coef == 0  # e.g. "0 = 5" or "3 = 3"


def check_work(lines: list[str]) -> Report:
    results: list[LineResult] = []
    var: str | None = None
    prev: LineResult | None = None
    first: LineResult | None = None
    for number, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        res = LineResult(number, text)
        results.append(res)
        try:
            eq = parse_equation(text, var)
        except MathError as e:
            res.error = str(e)
            continue
        var = var or eq.var
        res.equation, res.solution = eq, solve(eq)
        if first is None:
            first = res
        elif res.solution != prev.solution:
            change = (f"This line changes the answer from {prev.solution.describe(var or 'x')} "
                      f"to {res.solution.describe(var or 'x')}.")
            hint = diagnose(prev.equation, eq, var or "x")
            res.problem = f"{change} {hint}" if hint else change
        prev = res
    if first is None:
        raise MathError("no equations found to check")
    return Report(results, var or "x", first.solution, prev.solution, _is_finished(prev.equation))


def render_report(report: Report) -> str:
    var = report.var
    width = max(len(r.text) for r in report.lines)
    out = [f"Checking {len(report.lines)} lines (variable: {var})", ""]
    for r in report.lines:
        status = "ERROR" if r.error else "WRONG" if r.problem else "ok"
        out.append(f"  Line {r.number:<3} {r.text:<{width}}   {status}")
        note = r.error or r.problem
        if note:
            out.append(f"  {'':<8} -> {note}")
    out.append("")
    true, final = report.true_answer.describe(var), report.final_answer.describe(var)
    if report.all_good:
        out.append(f"Result: every step checks out. Final answer {final} is correct.")
        return "\n".join(out)
    summary = [f"Result: {report.problems} problem(s) found." if report.problems else "Result: every step is valid."]
    if report.final_answer != report.true_answer:
        summary.append(f"The final answer ({final}) is wrong; the first line gives {true}.")
    elif report.problems:
        summary.append(f"The final answer ({final}) is right, but only because the mistakes cancel out.")
    if not report.finished:
        summary.append(f"The last line isn't solved yet - it should look like {var} = a number.")
    out.append(" ".join(summary))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def _read_steps(args: list[str]) -> list[str]:
    if len(args) == 1:
        try:
            path = Path(args[0])
            if path.is_file():
                return path.read_text(encoding="utf-8").splitlines()
        except OSError:
            pass
    return args


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mathcheck",
        description="Solve linear equations step by step, or check someone's working.")
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("solve", help="solve an equation and show every step")
    s.add_argument("equation", help='e.g. "2(x + 3) = 14"')
    c = sub.add_parser("check", help="check worked steps, one equation per line")
    c.add_argument("steps", nargs="+",
                   help="a text file with one step per line, or the steps themselves in quotes")
    args = parser.parse_args(argv)
    try:
        if args.command == "solve":
            print(render_solution(args.equation))
            return 0
        report = check_work(_read_steps(args.steps))
        print(render_report(report))
        return 0 if report.all_good else 1
    except MathError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
