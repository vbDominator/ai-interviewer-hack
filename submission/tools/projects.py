"""Source snapshots of two small genuine projects, used to build extra test candidates.

ledgerlite : CSV transactions -> categories -> monthly summary, integer paise, sqlite cache.
             14 commits, the later ones change files that the earlier ones created.
wordfreq   : word counter, 5 commits.

COMMITS is a list of (subject, body, {path: text}) in order. A path given again replaces the file.
"""

# ------------------------------------------------------------------------------
# ledgerlite files, in versions
# ------------------------------------------------------------------------------
PARSER_V1 = '''"""Reads a CSV of transactions: date, description, amount."""
import csv


def read_rows(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for line in csv.reader(f):
            if line[0] == "date":
                continue
            rows.append({"date": line[0], "text": line[1], "amount": float(line[2])})
    return rows
'''

PARSER_V2 = '''"""Reads a CSV of transactions: date, description, amount.

Money is kept as whole paise (an int). Floats are not used: 0.1 + 0.2 is not 0.3,
and a monthly total that is off by one paise is a bug nobody can find later.
"""
import csv


def to_paise(text):
    """'12.50' -> 1250, '-3' -> -300, '0.5' -> 50. Extra decimals are cut off, not rounded."""
    text = text.strip()
    sign = -1 if text.startswith("-") else 1
    whole, _, frac = text.lstrip("+-").partition(".")
    return sign * (int(whole or "0") * 100 + int((frac + "00")[:2]))


def read_rows(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for line in csv.reader(f):
            if line[0] == "date":
                continue
            rows.append({"date": line[0], "text": line[1], "paise": to_paise(line[2])})
    return rows
'''

PARSER_V3 = '''"""Reads a CSV of transactions: date, description, amount.

Money is kept as whole paise (an int). Floats are not used: 0.1 + 0.2 is not 0.3,
and a monthly total that is off by one paise is a bug nobody can find later.

Bad rows do not stop the run. read_rows returns the good rows and a list of
(line number, message) for the bad ones, so the user can fix the whole file in one go.
"""
import csv
import datetime


def to_paise(text):
    """'12.50' -> 1250, '-3' -> -300, '0.5' -> 50. Extra decimals are cut off, not rounded."""
    text = text.strip()
    if not text or text in ("-", "+", "."):
        raise ValueError("empty amount")
    sign = -1 if text.startswith("-") else 1
    whole, _, frac = text.lstrip("+-").partition(".")
    if not (whole or "0").isdigit() or (frac and not frac.isdigit()):
        raise ValueError("not a number: %r" % text)
    return sign * (int(whole or "0") * 100 + int((frac + "00")[:2]))


def read_rows(path):
    """Return (rows, errors). Each row has line, date, text, paise."""
    rows, errors = [], []
    with open(path, newline="", encoding="utf-8") as f:
        for number, line in enumerate(csv.reader(f), 1):
            if number == 1 and line and line[0].strip().lower() == "date":
                continue
            if len(line) != 3:
                errors.append((number, "expected 3 columns, found %d" % len(line)))
                continue
            try:
                datetime.date.fromisoformat(line[0].strip())
                paise = to_paise(line[2])
            except ValueError as exc:
                errors.append((number, str(exc)))
                continue
            rows.append({"line": number, "date": line[0].strip(), "text": line[1].strip(), "paise": paise})
    return rows, errors
'''

RULES_V1 = '''"""Puts a transaction into a category by a word in its text."""

RULES = {"rent": "housing", "uber": "transport", "metro": "transport", "grocer": "food", "cafe": "food"}


def categorise(text):
    for word, category in RULES.items():
        if word in text.lower():
            return category
    return "other"
'''

RULES_V2 = '''"""Puts a transaction into a category.

The rules are a list in a JSON file, [{"match": "rent", "category": "housing"}, ...].
The FIRST rule whose word is in the text wins, so the order of the file is the priority.
Without a file the built-in list is used.
"""
import json

DEFAULT = [
    {"match": "rent", "category": "housing"},
    {"match": "uber", "category": "transport"},
    {"match": "metro", "category": "transport"},
    {"match": "grocer", "category": "food"},
    {"match": "cafe", "category": "food"},
]


def load_rules(path=None):
    if path is None:
        return list(DEFAULT)
    with open(path, encoding="utf-8") as f:
        rules = json.load(f)
    for rule in rules:
        if "match" not in rule or "category" not in rule:
            raise ValueError("every rule needs 'match' and 'category': %r" % (rule,))
    return rules


def categorise(text, rules):
    lowered = text.lower()
    for rule in rules:
        if rule["match"].lower() in lowered:
            return rule["category"]
    return "other"
'''

REPORT_V1 = '''"""Monthly totals per category."""
from ledgerlite.rules import categorise


def monthly(rows):
    out = {}
    for row in rows:
        month = row["date"][:7]
        cat = categorise(row["text"])
        out.setdefault(month, {})
        out[month][cat] = out[month].get(cat, 0) + row["amount"]
    return out
'''

REPORT_V2 = '''"""Monthly totals per category, in paise."""
from ledgerlite.rules import categorise


def monthly(rows, rules):
    """{'2026-03': {'food': -4500, ...}}. Months and categories are sorted so the output never changes."""
    out = {}
    for row in rows:
        month = row["date"][:7]
        cat = categorise(row["text"], rules)
        bucket = out.setdefault(month, {})
        bucket[cat] = bucket.get(cat, 0) + row["paise"]
    return dict((m, dict(sorted(c.items()))) for m, c in sorted(out.items()))


def format_paise(value):
    """-4550 -> '-45.50'"""
    sign = "-" if value < 0 else ""
    value = abs(value)
    return "%s%d.%02d" % (sign, value // 100, value % 100)
'''

STORE_V1 = '''"""Keeps imported rows in a sqlite file so that running the same file twice does not count it twice."""
import hashlib
import sqlite3


def open_db(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS rows (hash TEXT PRIMARY KEY, date TEXT, text TEXT, paise INTEGER)")
    return db


def row_hash(row):
    return hashlib.sha1(("%d|%s|%s|%d" % (row["line"], row["date"], row["text"], row["paise"])).encode()).hexdigest()


def add_rows(db, rows):
    """Insert rows that are not there yet. Returns how many were new."""
    new = 0
    for row in rows:
        cur = db.execute("INSERT OR IGNORE INTO rows VALUES (?, ?, ?, ?)", (row_hash(row), row["date"], row["text"], row["paise"]))
        new += cur.rowcount
    db.commit()
    return new


def all_rows(db):
    return [{"date": d, "text": t, "paise": p} for d, t, p in db.execute("SELECT date, text, paise FROM rows ORDER BY date, text, paise")]
'''

STORE_V2 = '''"""Keeps imported rows in a sqlite file so that running the same file twice does not count it twice.

A row is identified by its content plus how many identical rows came before it in the SAME file
(two coffees for the same price on the same day are two rows, not one). The line number is NOT used:
when the file was edited or a header was added, every line moved and the whole file was imported again.
"""
import hashlib
import sqlite3


def open_db(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS rows (hash TEXT PRIMARY KEY, date TEXT, text TEXT, paise INTEGER)")
    return db


def row_hashes(rows):
    """One hash per row, in order. The n-th identical row of a file always gets the same hash."""
    seen = {}
    out = []
    for row in rows:
        key = (row["date"], row["text"], row["paise"])
        n = seen.get(key, 0)
        seen[key] = n + 1
        out.append(hashlib.sha1(("%s|%s|%d|%d" % (key + (n,))).encode()).hexdigest())
    return out


def add_rows(db, rows):
    """Insert rows that are not there yet. Returns how many were new."""
    new = 0
    for h, row in zip(row_hashes(rows), rows):
        cur = db.execute("INSERT OR IGNORE INTO rows VALUES (?, ?, ?, ?)", (h, row["date"], row["text"], row["paise"]))
        new += cur.rowcount
    db.commit()
    return new


def all_rows(db):
    return [{"date": d, "text": t, "paise": p} for d, t, p in db.execute("SELECT date, text, paise FROM rows ORDER BY date, text, paise")]
'''

CLI_V1 = '''"""ledgerlite FILE : print the rows of a transactions file."""
import sys

from ledgerlite.parser import read_rows


def main():
    for row in read_rows(sys.argv[1]):
        print(row["date"], row["text"], row["amount"])


if __name__ == "__main__":
    main()
'''

CLI_V2 = '''"""ledgerlite summary FILE : monthly totals per category."""
import argparse

from ledgerlite.parser import read_rows
from ledgerlite.report import format_paise, monthly
from ledgerlite.rules import load_rules


def build_parser():
    p = argparse.ArgumentParser(prog="ledgerlite")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("summary", help="monthly totals per category")
    s.add_argument("file")
    s.add_argument("--rules", help="JSON file with the category rules")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    rows, errors = read_rows(args.file)
    totals = monthly(rows, load_rules(args.rules))
    for month, cats in totals.items():
        print(month)
        for cat, value in cats.items():
            print("  %-10s %10s" % (cat, format_paise(value)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

CLI_V3 = '''"""ledgerlite summary FILE : monthly totals per category.

Exit code 0 when every row was read, 2 when some rows were bad (the good rows are still summed).
"""
import argparse
import json
import sys

from ledgerlite.parser import read_rows
from ledgerlite.report import format_paise, monthly
from ledgerlite.rules import load_rules
from ledgerlite.store import add_rows, all_rows, open_db


def build_parser():
    p = argparse.ArgumentParser(prog="ledgerlite")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("summary", help="monthly totals per category")
    s.add_argument("file")
    s.add_argument("--rules", help="JSON file with the category rules")
    s.add_argument("--json", action="store_true", help="print JSON instead of a table")
    s.add_argument("--db", help="sqlite file that remembers imported rows, so a re-run is not counted twice")
    return p


def main(argv=None, out=None):
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    rows, errors = read_rows(args.file)
    for number, message in errors:
        print("line %d: %s" % (number, message), file=sys.stderr)
    if args.db:
        db = open_db(args.db)
        add_rows(db, rows)
        rows = all_rows(db)
        db.close()
    totals = monthly(rows, load_rules(args.rules))
    if args.json:
        json.dump(totals, out, indent=2, sort_keys=True)
        out.write("\\n")
    else:
        for month, cats in totals.items():
            out.write(month + "\\n")
            for cat, value in cats.items():
                out.write("  %-10s %10s\\n" % (cat, format_paise(value)))
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

TEST_PARSER = '''import os
import tempfile
import unittest

from ledgerlite.parser import read_rows, to_paise


def write(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
    f.write(text)
    f.close()
    return f.name


class ToPaise(unittest.TestCase):
    def test_whole_and_decimal(self):
        self.assertEqual(to_paise("12.50"), 1250)
        self.assertEqual(to_paise("3"), 300)

    def test_negative(self):
        self.assertEqual(to_paise("-3.07"), -307)

    def test_one_decimal_digit(self):
        self.assertEqual(to_paise("0.5"), 50)

    def test_extra_digits_are_cut_not_rounded(self):
        self.assertEqual(to_paise("1.999"), 199)

    def test_no_float_error(self):
        self.assertEqual(to_paise("0.1") + to_paise("0.2"), to_paise("0.3"))

    def test_rejects_text(self):
        with self.assertRaises(ValueError):
            to_paise("abc")

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            to_paise(" ")


class ReadRows(unittest.TestCase):
    def test_header_is_skipped(self):
        path = write("date,text,amount\\n2026-03-01,cafe,-4.50\\n")
        rows, errors = read_rows(path)
        os.unlink(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(errors, [])

    def test_bad_rows_are_collected_with_line_numbers(self):
        path = write("date,text,amount\\n2026-03-01,cafe,-4.50\\nnot-a-date,x,1\\n2026-03-02,y,abc\\n2026-03-03,short\\n")
        rows, errors = read_rows(path)
        os.unlink(path)
        self.assertEqual([n for n, _m in errors], [3, 4, 5])
        self.assertEqual(len(rows), 1)

    def test_line_numbers_are_kept_on_good_rows(self):
        path = write("date,text,amount\\n2026-03-01,a,1\\n2026-03-02,b,2\\n")
        rows, _ = read_rows(path)
        os.unlink(path)
        self.assertEqual([r["line"] for r in rows], [2, 3])
'''

TEST_RULES = '''import json
import os
import tempfile
import unittest

from ledgerlite.rules import DEFAULT, categorise, load_rules


class Rules(unittest.TestCase):
    def test_default_rules(self):
        self.assertEqual(categorise("Monthly RENT march", load_rules()), "housing")

    def test_unknown_is_other(self):
        self.assertEqual(categorise("something odd", load_rules()), "other")

    def test_first_matching_rule_wins(self):
        rules = [{"match": "uber eats", "category": "food"}, {"match": "uber", "category": "transport"}]
        self.assertEqual(categorise("UBER EATS order", rules), "food")
        self.assertEqual(categorise("uber ride", rules), "transport")

    def test_order_decides(self):
        rules = [{"match": "uber", "category": "transport"}, {"match": "uber eats", "category": "food"}]
        self.assertEqual(categorise("uber eats order", rules), "transport")

    def test_rules_from_a_file(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump([{"match": "gym", "category": "health"}], f)
        f.close()
        self.assertEqual(categorise("gym fee", load_rules(f.name)), "health")
        os.unlink(f.name)

    def test_rule_without_a_category_is_rejected(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump([{"match": "gym"}], f)
        f.close()
        with self.assertRaises(ValueError):
            load_rules(f.name)
        os.unlink(f.name)

    def test_default_list_is_copied(self):
        rules = load_rules()
        rules.append({"match": "x", "category": "y"})
        self.assertEqual(len(load_rules()), len(DEFAULT))
'''

TEST_REPORT = '''import unittest

from ledgerlite.report import format_paise, monthly
from ledgerlite.rules import load_rules

ROWS = [
    {"date": "2026-03-01", "text": "cafe", "paise": -450},
    {"date": "2026-03-05", "text": "grocer", "paise": -1250},
    {"date": "2026-04-01", "text": "rent", "paise": -500000},
    {"date": "2026-03-09", "text": "salary", "paise": 8000000},
]


class Monthly(unittest.TestCase):
    def test_totals_per_month_and_category(self):
        t = monthly(ROWS, load_rules())
        self.assertEqual(t["2026-03"]["food"], -1700)
        self.assertEqual(t["2026-03"]["other"], 8000000)

    def test_months_are_sorted(self):
        self.assertEqual(list(monthly(ROWS, load_rules())), ["2026-03", "2026-04"])

    def test_categories_are_sorted(self):
        self.assertEqual(list(monthly(ROWS, load_rules())["2026-03"]), ["food", "other"])

    def test_format_negative(self):
        self.assertEqual(format_paise(-4550), "-45.50")

    def test_format_small(self):
        self.asertEqual(format_paise(5), "0.05")
'''

TEST_STORE = '''import unittest

from ledgerlite.store import add_rows, all_rows, open_db, row_hashes

def rows(*items):
    return [{"line" : i+2, "date" : d, "text": t, "paise" : p} for i, (d, t,p) in enumerate(items)]

class Store(unittest.TestCase):
    def test_running_the_same_file_twice_adds_nothing(self):
        db = open_db(":memory:")
        data = rows(("2026-03-01", "cafe", -450), ("2026-03-02", "metro", -300))
        self.assertEqual(add_rows(db, data), 2)
        self.assertEqual(add_rows(db, data), 0)
        self.assertEqual(len(all_rows(db)), 2)

    def test_two_identical_rows_in_one_file_are_both_kept(self):
        db = open_db(":memory:")
        data = rows(("2026-03-01", "cafe", -450), ("2026-03-01", "cafe", -450))
        self.assertEqual(add_rows(db, data), 2)

    def test_moved_lines_are_not_new_rows(self):
        db = open_db(":memory:")
        add_rows(db, rows(("2026-03-01", "cafe", -450)))
        shifted = [{"line": 9, "date": "2026-03-01", "text": "cafe", "paise": -450}]
        self.assertEqual(add_rows(db, shifted), 0)

    def test_hash_of_nth_identical_row_is_stable(self):
        a = row_hashes(rows(("2026-03-01", "cafe", -450), ("2026-03-01", "cafe", -450)))
        b = row_hashes(rows(("2026-03-02", "x", 1), ("2026-03-01", "cafe", -450), ("2026-03-01", "cafe", -450)))
        self.assertEqual(a, b[1:])
        self.assertNotEqual(a[0], a[1])
'''

TEST_CLI = '''import io
import os
import tempfile
import unittest

from ledgerlite.cli import main

CSV = "date,text,amount\\n2026-03-01,cafe,-4.50\\n2026-03-02,grocer,-12.50\\n"


def write(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
    f.write(text)
    f.close()
    return f.name


class Cli(unittest.TestCase):
    def test_table_output(self):
        path, out = write(CSV), io.StringIO()
        code = main(["summary", path], out=out)
        os.unlink(path)
        self.assertEqual(code, 0)
        self.assertIn("food", out.getvalue())
        self.assertIn("-17.00", out.getvalue())

    def test_json_output_is_stable(self):
        path = write(CSV)
        a, b = io.StringIO(), io.StringIO()
        main(["summary", path, "--json"], out=a)
        main(["summary", path, "--json"], out=b)
        os.unlink(path)
        self.assertEqual(a.getvalue(), b.getvalue())
        self.assertIn("-1700", a.getvalue())

    def test_bad_rows_give_exit_code_two_but_good_rows_count(self):
        path, out = write(CSV + "oops,x,1\\n"), io.StringIO()
        code = main(["summary", path], out=out)
        os.unlink(path)
        self.assertEqual(code, 2)
        self.assertIn("-17.00", out.getvalue())

    def test_db_makes_a_rerun_safe(self):
        path = write(CSV)
        db = path + ".db"
        a, b = io.StringIO(), io.StringIO()
        main(["summary", path, "--db", db], out=a)
        main(["summary", path, "--db", db], out=b)
        os.unlink(path)
        os.unlink(db)
        self.assertEqual(a.getvalue(), b.getvalue())
'''

FIRST_TEST = '''import unittest

from ledgerlite.parser import read_rows


class T(unittest.TestCase):
    def test_reads_sample(self):
        self.assertTrue(len(read_rows("sample/march.csv")) >= 1)
'''

README_V1 = "# ledgerlite\n\nReads a CSV of bank transactions and prints totals.\n"
README_V2 = '''# ledgerlite

Reads a CSV of bank transactions (date, text, amount), puts every row in a category and prints
the total per month and category. Plain Python, standard library only.

    python -m ledgerlite summary march.csv
    python -m ledgerlite summary march.csv --rules my_rules.json --json
    python -m ledgerlite summary march.csv --db ledger.db

## Design notes

- Money is stored as integer paise. I started with floats and a total was off by a paisa.
- The category rules are an ordered list; the first rule whose word is in the text wins.
- `--db` remembers imported rows in sqlite. A row is identified by its content and by how many
  identical rows came before it in the file, not by its line number.
- Bad rows are collected with their line numbers; the exit code is 2 if there were any.

## Tests

    python -m unittest discover -s tests -v
'''

MAIN_PY = "from ledgerlite.cli import main\nraise SystemExit(main())\n"
INIT_PY = '"""ledgerlite: monthly totals from a bank CSV."""\n'
SAMPLE_CSV = "date,text,amount\n2026-03-01,Cafe Aroma,-4.50\n2026-03-02,Grocer Fresh,-12.50\n2026-03-03,Uber ride,-8.00\n2026-03-05,Salary,800.00\n2026-04-01,Rent April,-5000.00\n"

REPORT_V15 = REPORT_V2.replace("def monthly(rows, rules):", "def monthly(rows):").replace('categorise(row["text"], rules)', 'categorise(row["text"])')


def _ledger_commits():
    c = []
    c.append(("initial commit: read the csv", "", {"README.md": README_V1, "ledgerlite/__init__.py": INIT_PY, "ledgerlite/parser.py": PARSER_V1}))
    c.append(("print rows from the command line", "", {"ledgerlite/cli.py": CLI_V1, "sample/march.csv": SAMPLE_CSV}))
    c.append(("categories by a word in the text", "", {"ledgerlite/rules.py": RULES_V1}))
    c.append(("monthly totals", "", {"ledgerlite/report.py": REPORT_V1}))
    c.append(("first tests for the parser", "", {"tests/__init__.py": "", "tests/test_parser.py": FIRST_TEST}))
    c.append((
        "switch money from float to integer paise",
        "0.1 + 0.2 gave 0.30000000000000004 and a monthly total was off by one paisa. "
        "All amounts are ints now; the report formats them.",
        {"ledgerlite/parser.py": PARSER_V2, "ledgerlite/report.py": REPORT_V15, "ledgerlite/cli.py": CLI_V1.replace('row["amount"]', 'row["paise"]')},
    ))
    c.append(("rules from a json file, first match wins", "", {"ledgerlite/rules.py": RULES_V2, "ledgerlite/report.py": REPORT_V2}))
    c.append(("argparse instead of reading sys.argv by hand", "", {"ledgerlite/cli.py": CLI_V2, "ledgerlite/__main__.py": MAIN_PY}))
    c.append(("sqlite store so a file is not counted twice", "", {"ledgerlite/store.py": STORE_V1, "README.md": README_V2}))
    c.append((
        "fix: rows imported twice when the file was edited",
        "The row hash used the line number. After I added a header line to my export every row moved by one "
        "and the\nwhole file was imported again. The hash now uses the content plus how many identical rows came before.",
        {"ledgerlite/store.py": STORE_V2},
    ))
    c.append(("collect bad rows with line numbers instead of stopping", "", {"ledgerlite/parser.py": PARSER_V3, "tests/test_parser.py": TEST_PARSER}))
    c.append(("--json output and --db option", "", {"ledgerlite/cli.py": CLI_V3}))
    c.append(("tests for rules, report, store and cli", "", {"tests/test_rules.py": TEST_RULES, "tests/test_report.py": TEST_REPORT, "tests/test_store.py": TEST_STORE, "tests/test_cli.py": TEST_CLI}))
    c.append(("docs: design notes", "", {"README.md": README_V2 + "\nExit code 2 means some rows were bad.\n"}))
    return c


LEDGER_COMMITS = _ledger_commits()

# ------------------------------------------------------------------------------
# wordfreq
# ------------------------------------------------------------------------------
WF_COUNTER = '''"""Counts words in a text."""
import re

STOP = {"the", "a", "an", "and", "of", "to", "in", "is", "it"}


def words(text):
    return re.findall(r"[a-z']+", text.lower())


def count(text, stop=True):
    """{word: count}. Stop words are skipped unless stop=False."""
    out = {}
    for w in words(text):
        if stop and w in STOP:
            continue
        out[w] = out.get(w, 0) + 1
    return out


def top(counts, n):
    """The n most common words; ties are sorted by the word so the order never changes."""
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
'''

WF_CLI = '''"""wordfreq FILE [-n N] : the N most common words."""
import argparse

from wordfreq.counter import count, top


def main(argv=None):
    p = argparse.ArgumentParser(prog="wordfreq")
    p.add_argument("file")
    p.add_argument("-n", type=int, default=10)
    p.add_argument("--all", action="store_true", help="do not skip stop words")
    a = p.parse_args(argv)
    with open(a.file, encoding="utf-8") as f:
        counts = count(f.read(), stop=not a.all)
    for word, n in top(counts, a.n):
        print("%5d %s" % (n, word))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

WF_TEST = '''import unittest

from wordfreq.counter import count, top


class Counter(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(count("a cat and a cat sat"), {"cat": 2, "sat": 1})

    def test_stop_words_can_be_kept(self):
        self.assertEqual(count("the cat", stop=False), {"the": 1, "cat": 1})

    def test_top_breaks_ties_by_word(self):
        self.assertEqual(top({"b": 1, "a": 1, "c": 2}, 3), [("c", 2), ("a", 1), ("b", 1)])

    def test_apostrophes_stay(self):
        self.assertEqual(count("don't stop"), {"don't": 1, "stop": 1})

    def test_empty(self):
        self.assertEqual(count(""), {})

    def test_case_is_ignored(self):
        self.assertEqual(count("Cat cat CAT"), {"cat": 3})
'''

WF_V1 = '''"""Counts words in a text."""
import re


def words(text):
    return re.findall(r"[a-z']+", text.lower())


def count(text):
    out = {}
    for w in words(text):
        out[w] = out.get(w, 0) + 1
    return out
'''

WF_V2 = WF_COUNTER.replace("key=lambda kv: (-kv[1], kv[0])", "key=lambda kv: -kv[1]").replace("; ties are sorted by the word so the order never changes", "")
WF_MAIN = "from wordfreq.cli import main\nraise SystemExit(main())\n"
WF_TEST_NO_TIES = WF_TEST.replace(
    '    def test_top_breaks_ties_by_word(self):\n'
    '        self.assertEqual(top({"b": 1, "a": 1, "c": 2}, 3), [("c", 2), ("a", 1), ("b", 1)])\n\n',
    "",
)
WF_COMMITS = [
    ("initial commit: count words", "", {"README.md": "# wordfreq\n\nCounts words.\n", "wordfreq/__init__.py": "", "wordfreq/counter.py": WF_V1}),
    ("stop words and top n", "", {"wordfreq/counter.py": WF_V2}),
    ("command line", "", {"wordfreq/cli.py": WF_CLI, "wordfreq/__main__.py": WF_MAIN}),
    ("tests", "", {"tests/__init__.py": "", "tests/test_counter.py": WF_TEST_NO_TIES}),
    (
        "fix: ties were printed in a different order on every run",
        "Sorting by count alone left ties in dict order. Sort by (-count, word).",
        {"wordfreq/counter.py": WF_COUNTER, "tests/test_counter.py": WF_TEST},
    ),
]