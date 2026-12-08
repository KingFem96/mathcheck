import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction

from mathcheck import (Linear, MathError, check_work, format_linear, main,
                       parse_equation, solve, solve_steps)


def answer(text):
    return solve(parse_equation(text))


class ParseTests(unittest.TestCase):
    def test_brackets_and_implicit_multiplication(self):
        eq = parse_equation("2(x + 3) - 4x = 3x")
        self.assertEqual(eq.left, Linear(Fraction(-2), Fraction(6)))
        self.assertEqual(eq.right, Linear(Fraction(3), Fraction(0)))

    def test_decimals_and_fractions_stay_exact(self):
        self.assertEqual(answer("0.5x = 1/3").value, Fraction(2, 3))

    def test_unicode_minus_and_times(self):
        self.assertEqual(answer("3×x − 1 = 8").value, 3)

    def test_other_variable_names(self):
        eq = parse_equation("5n - 2 = 13")
        self.assertEqual(eq.var, "n")
        self.assertEqual(solve(eq).value, 3)

    def test_errors(self):
        bad = {
            "x^2 = 4": "powers",
            "x * x = 4": "linear",
            "x + y = 3": "two variables",
            "x = 3 = 3": "exactly one",
            "2x + = 5": "ends too early",
            "(x + 1 = 2": "missing ')'",
            "x / 0 = 1": "division by zero",
            "x $ 2 = 1": "'$'",
            " = 4": "empty",
        }
        for text, message in bad.items():
            with self.subTest(text=text):
                with self.assertRaises(MathError) as ctx:
                    parse_equation(text)
                self.assertIn(message, str(ctx.exception))


class SolveTests(unittest.TestCase):
    def test_one_solution(self):
        self.assertEqual(answer("2x + 3 = 11").value, 4)
        self.assertEqual(answer("3(x - 2) = x + 4").value, 5)
        self.assertEqual(answer("7 = 2x + 1").value, 3)

    def test_no_solution_and_all_numbers(self):
        self.assertEqual(answer("2x + 1 = 2x + 5").kind, "none")
        self.assertEqual(answer("2(x + 1) = 2x + 2").kind, "all")

    def test_steps_end_at_the_answer(self):
        _, steps, sol = solve_steps("2(x + 3) = 14")
        self.assertEqual([s.equation for s in steps],
                         ["2(x + 3) = 14", "2x + 6 = 14", "2x = 8", "x = 4"])
        self.assertEqual(sol.value, 4)

    def test_variable_on_the_right_gets_swapped(self):
        _, steps, _ = solve_steps("10 = 5x")
        self.assertEqual(steps[1].explanation, "Swap the sides so the variable is on the left")
        self.assertEqual(steps[-1].equation, "x = 2")

    def test_fraction_coefficient(self):
        _, steps, sol = solve_steps("x/2 + 1 = 4")
        self.assertEqual(steps[-1].explanation, "Multiply both sides by 2")
        self.assertEqual(sol.value, 6)

    def test_format(self):
        self.assertEqual(format_linear(Linear(Fraction(-1), Fraction(-3, 2))), "-x - 3/2")
        self.assertEqual(format_linear(Linear(Fraction(1, 2), Fraction(0)), "t"), "(1/2)t")


class CheckTests(unittest.TestCase):
    def test_correct_work(self):
        report = check_work(["2x + 3 = 11", "2x = 8", "x = 4"])
        self.assertTrue(report.all_good)

    def test_sign_error_when_moving_a_term(self):
        report = check_work(["2x + 3 = 11", "2x = 11 + 3", "2x = 14", "x = 7"])
        self.assertFalse(report.all_good)
        wrong = [r for r in report.lines if r.problem]
        self.assertEqual([r.number for r in wrong], [2])
        self.assertIn("sign error", wrong[0].problem)
        self.assertIn("should become -3", wrong[0].problem)

    def test_only_one_side_divided(self):
        report = check_work(["4x = 12", "x = 12"])
        self.assertIn("only the left side was divided by 4", report.lines[1].problem)

    def test_only_one_side_subtracted(self):
        report = check_work(["2x + 3 = 11", "2x = 11"])
        self.assertIn("3 was taken away from the left side but not the right", report.lines[1].problem)

    def test_unfinished_work(self):
        report = check_work(["2x + 3 = 11", "2x = 8"])
        self.assertEqual(report.problems, 0)
        self.assertFalse(report.finished)
        self.assertFalse(report.all_good)

    def test_unreadable_line_is_reported_and_skipped(self):
        report = check_work(["2x + 3 = 11", "2x = 8 =", "x = 4"])
        self.assertIsNotNone(report.lines[1].error)
        self.assertEqual(report.final_answer.value, 4)

    def test_blank_lines_and_comments_ignored(self):
        report = check_work(["# homework q1", "", "x + 1 = 2", "x = 1"])
        self.assertTrue(report.all_good)
        self.assertEqual([r.number for r in report.lines], [3, 4])

    def test_nothing_to_check(self):
        with self.assertRaises(MathError):
            check_work(["# just a comment"])


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_solve(self):
        code, out, _ = self.run_cli("solve", "2(x + 3) = 14")
        self.assertEqual(code, 0)
        self.assertIn("Answer: x = 4", out)
        self.assertIn("both sides match", out)

    def test_check_exit_codes(self):
        self.assertEqual(self.run_cli("check", "x + 1 = 3", "x = 2")[0], 0)
        self.assertEqual(self.run_cli("check", "x + 1 = 3", "x = 4")[0], 1)
        self.assertEqual(self.run_cli("solve", "x + y = 1")[0], 2)


if __name__ == "__main__":
    unittest.main()
