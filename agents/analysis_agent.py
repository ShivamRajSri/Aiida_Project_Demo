import re

from agents.base import Reply, Session, find_formulas, find_pks
from tools.mcp_server import call_tool

PROCESS_COLUMNS = ["PK", "Type", "Formula", "Status", "Energy (eV)", "Band gap (eV)", "Created"]
PERIODS = {"hour": 1 / 24, "day": 1, "week": 7, "month": 30, "year": 365}


def describe_status(row: dict) -> str:
    if row["exit_status"] is None:
        return row["state"].capitalize()
    return "Finished OK" if row["exit_status"] == 0 else f"Failed [{row['exit_status']}]"


class AnalysisAgent:
    """Turns a question about stored data into a query. Answers come straight from the tool result."""

    def handle(self, message: str, session: Session) -> Reply:
        lowered = message.lower()
        if re.search(r"\bstructures?\b", lowered) and not re.search(r"band ?gap|energ|calculation|workflow", lowered):
            return self._simple_table("structures", call_tool("list_structures"),
                                      {"PK": "pk", "Formula": "formula", "Atoms": "atoms", "Description": "description"})
        if re.search(r"\bcodes?\b", lowered) and "exit code" not in lowered:
            return self._simple_table("codes", call_tool("list_codes"),
                                      {"Label": "label", "Plugin": "plugin", "Computer": "computer"})

        pks = find_pks(message)
        points_back = re.search(r"\b(it|its|that|this|the last|my last)\b", lowered)
        if not pks and points_back and session.last_process and not re.search(r"calculations|this (week|month)", lowered):
            pks = [session.last_process]
        if pks:
            return self._by_pk(pks)

        filters, labels = self.parse_filters(message)
        rows = call_tool("query_processes", **filters)
        if re.search(r"\bhow many\b|\bcount\b|number of", lowered):
            lead = f"There {'is' if len(rows) == 1 else 'are'} **{len(rows)}** matching"
        else:
            lead = f"Found **{len(rows)}**"
        text = f"{lead} {'process' if len(rows) == 1 else 'processes'}"
        text += f" ({', '.join(labels)})." if labels else "."
        if not rows:
            return Reply(text=text + " Try removing a filter.")
        return Reply(text=text, table=self._table(rows), process_pk=rows[0]["pk"] if len(rows) == 1 else None)

    @staticmethod
    def parse_filters(message: str) -> tuple[dict, list[str]]:
        """Return the query arguments and a readable list of the filters that were understood."""
        text, filters, labels = message.lower(), {}, []

        if "gap" in text:
            number = r"(\d+(?:\.\d+)?)"
            between = re.search(rf"between\s+{number}\s*(?:ev)?\s+and\s+{number}", text)
            low = re.search(rf"(?:>=?|greater than|more than|larger than|bigger than|above|over|at least)\s*{number}", text)
            high = re.search(rf"(?:<=?|less than|smaller than|lower than|below|under|at most)\s*{number}", text)
            if between:
                filters["bandgap_min"], filters["bandgap_max"] = sorted(map(float, between.groups()))
                labels.append(f"band gap {filters['bandgap_min']:g}-{filters['bandgap_max']:g} eV")
            else:
                if low:
                    filters["bandgap_min"] = float(low[1])
                    labels.append(f"band gap > {low[1]} eV")
                if high:
                    filters["bandgap_max"] = float(high[1])
                    labels.append(f"band gap < {high[1]} eV")

        containing = re.search(r"\b(?:containing|contains?|with|including)\s+([A-Z][a-z]?)\b", message)
        if containing and re.search(r"contain|includ", text):
            filters["elements"] = [containing[1]]
            labels.append(f"contains {containing[1]}")
        else:
            formulas = find_formulas(message)
            if formulas:
                filters["formula"] = formulas[0]
                labels.append(formulas[0])

        if re.search(r"\bfail|\bcrash|\bunsuccessful", text):
            filters["status"] = "failed"
        elif re.search(r"\brunning|\bactive|in progress", text):
            filters["status"] = "running"
        elif re.search(r"\bsuccess|completed|finished ok", text):
            filters["status"] = "ok"
        elif re.search(r"\bfinished\b", text):
            filters["status"] = "finished"
        if "status" in filters:
            labels.append({"ok": "successful"}.get(filters["status"], filters["status"]))

        for pattern, kind in ((r"relax|geometry|optimi[sz]ation", "PwRelaxWorkChain"),
                              (r"band ?structures?|bands\b", "PwBandsWorkChain"), (r"\bscf\b", "PwCalculation")):
            if re.search(pattern, text):
                filters["kind"] = kind
                labels.append(kind)
                break

        period = re.search(r"\b(?:last|past|this|in the last)\s+(\d+)?\s*(hour|day|week|month|year)s?\b", text)
        if period or "today" in text:
            count, unit = (int(period[1] or 1), period[2]) if period else (1, "day")
            filters["since_days"] = count * PERIODS[unit]
            labels.append(f"last {count} {unit}{'s' if count != 1 else ''}")

        column = "bandgap" if "gap" in text else "energy"
        if re.search(r"\b(lowest|smallest|minimum|most stable)\b", text):
            filters.update(sort=column, limit=1)
            labels.append(f"lowest {'band gap' if column == 'bandgap' else 'energy'}")
        elif re.search(r"\b(highest|largest|maximum|biggest)\b", text):
            filters.update(sort=column, descending=True, limit=1)
            labels.append(f"highest {'band gap' if column == 'bandgap' else 'energy'}")
        elif re.search(r"\b(latest|newest|most recent)\b", text):
            filters.update(sort="ctime", descending=True, limit=1)
            labels.append("most recent")
        return filters, labels

    def _by_pk(self, pks: list[int]) -> Reply:
        rows = call_tool("query_processes", pks=pks)
        missing = sorted(set(pks) - {r["pk"] for r in rows})
        notes = f"No process with PK {', '.join(map(str, missing))}." if missing else ""
        if not rows:
            return Reply(text=notes + " Ask me to list the calculations to see what is there.")
        if len(rows) > 1:
            return Reply(text=f"Here are the {len(rows)} processes side by side. {notes}".strip(), table=self._table(rows))
        row = rows[0]
        text = f"**{row['type']} {row['pk']}** ({row['formula']}): {describe_status(row)}."
        if row["exit_status"]:
            text += f" {row['exit_message']} Ask me why it failed to see how to fix it."
        return Reply(text=f"{text} {notes}".strip(), table=self._table(rows), process_pk=row["pk"])

    @staticmethod
    def _table(rows: list[dict]) -> dict:
        def value(x):
            return "–" if x is None else f"{x:g}"
        return {"columns": PROCESS_COLUMNS,
                "rows": [[r["pk"], r["type"], r["formula"], describe_status(r), value(r["energy"]),
                          value(r["bandgap"]), r["ctime"].strftime("%Y-%m-%d %H:%M")] for r in rows]}

    @staticmethod
    def _simple_table(noun: str, rows: list[dict], columns: dict) -> Reply:
        return Reply(text=f"The database has **{len(rows)}** {noun}.",
                     table={"columns": list(columns), "rows": [[r[k] for k in columns.values()] for r in rows]})
