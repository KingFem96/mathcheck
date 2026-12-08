# mathcheck

Solve linear equations step by step, or check someone's working and find the line where it goes wrong.

It doesn't just say "wrong". It guesses **why**: a sign error when moving a term, dividing only one side, taking something away from one side but not the other.

No installs needed. It uses only the Python standard library, and all arithmetic is exact (fractions, not decimals), so `1/3` stays `1/3`.

## Solve an equation

```
python mathcheck.py solve "2(x + 3) = 14"
```

```
Solving: 2(x + 3) = 14

  1. Start with the equation
       2(x + 3) = 14
  2. Expand brackets and combine like terms on each side
       2x + 6 = 14
  3. Subtract 6 from both sides
       2x = 8
  4. Divide both sides by 2
       x = 4

Answer: x = 4
Check:  put x = 4 back in -> left side = 14, right side = 14 (both sides match)
```

## Check someone's working

Put one step per line in a text file (lines starting with `#` are ignored):

```
python mathcheck.py check examples/sign_error.txt
```

```
Checking 4 lines (variable: x)

  Line 2   2x + 3 = 11   ok
  Line 3   2x = 11 + 3   WRONG
           -> This line changes the answer from x = 4 to x = 7. Looks like a sign error: when 3 moves to the other side of the = sign it should become -3.
  Line 4   2x = 14       ok
  Line 5   x = 7         ok

Result: 1 problem(s) found. The final answer (x = 7) is wrong; the first line gives x = 4.
```

You can also type the steps straight in:

```
python mathcheck.py check "4x = 12" "x = 12"
```

The exit code is `0` when the work is fully correct, `1` when there's a mistake, and `2` when a line can't be read.

## What it understands

- Brackets and implicit multiplication: `3(x - 2)`, `2x`
- Decimals and fractions: `0.5x = 1/3`
- Any one-letter variable: `5n - 2 = 13`
- Special cases: no solution (`2x + 1 = 2x + 5`) and every number is a solution (`2(x + 1) = 2x + 2`)
- Clear error messages for anything else (`x^2`, two variables, a missing bracket)

## How it works

1. A small **recursive-descent parser** reads each side of the equation into the form `a*x + b`.
2. The **solver** moves the variable terms left and the numbers right, then divides, recording each step.
3. The **checker** solves every line on its own. A correct step never changes the answer, so the first line whose answer differs from the line above it is the mistake.
4. The **diagnosis** compares the two lines to spot common slip-ups: a term that crossed the `=` without changing sign, or an operation done to only one side.

## Run the tests

```
python -m unittest -v
```

## About

Built in Python with Claude as an AI coding assistant.
