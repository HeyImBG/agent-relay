"""Count distinct completed tasks. Retries do not create extra samples."""
from collections import Counter
from html import escape

from . import state


def results(tasks):
    workers, categories, difficulties = Counter(), Counter(), Counter()
    for task in tasks:
        success = task["status"] == "passed" and task.get("review") != "fail"
        categories[task["category"], success] += 1
        difficulties[str(task["difficulty"]), success] += 1
        outcomes = {}
        for row in task["attempts"]:
            if row["result"] not in ("quota", "unavailable"):
                name = f"{row['name']} ({row['provider']}/{row['model']})"
                outcomes[name] = row["result"] == "passed" and success
        for name, won in outcomes.items():
            workers[name, won] += 1
    return {"Worker": workers, "Category": categories, "Difficulty": difficulties}


def rows(label, counts):
    yield label, "Tasks", "Passed", "Failed", "Pass rate"
    for name in sorted({name for name, won in counts}):
        wins, losses = counts[name, True], counts[name, False]
        total = wins + losses
        rate = f"{wins / total:.1%}" if total >= 3 else "-"
        yield name, str(total), str(wins), str(losses), rate


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Relay results</title>
<style>
:root {color-scheme:dark; background:#10151d; color:#e4edf7; font:16px/1.5 system-ui}
body {max-width:56rem; margin:4vh auto; padding:0 1rem}
p {color:#b4c5d6} section {overflow:auto; margin:2rem 0}
table {border-collapse:collapse; width:100%; background:#172130}
th,td {padding:.6rem 1rem; text-align:right; border-bottom:1px solid #334056;
       font-variant-numeric:tabular-nums}
th {color:#83e0cc} :is(th,td):first-child {text-align:left; overflow-wrap:anywhere}
</style>
<body><h1>Relay results</h1>"""


def report(html):
    groups = results(state.history())
    note = ("Completed tasks only. Rates need at least 3 tasks. "
            "Each worker counts once per task. Quota and unavailable attempts are excluded.")
    if not groups["Category"]:
        note = "No completed tasks."
    print(PAGE + "<p>" + note + "</p>" if html else note)
    for label, counts in groups.items():
        if not counts:
            continue
        table = list(rows(label, counts))
        if html:
            print("<section><table>")
            for index, row in enumerate(table):
                tag = "td" if index else "th"
                cells = "".join(f"<{tag}>{escape(value)}</{tag}>" for value in row)
                print(f"<tr>{cells}</tr>")
            print("</table></section>")
        else:
            width = max(len(row[0]) for row in table)
            print()
            for name, total, wins, losses, rate in table:
                print(f"{name:<{width}}  {total:>5}  {wins:>6}  {losses:>6}  {rate:>9}")
    if html:
        print("</body></html>")
