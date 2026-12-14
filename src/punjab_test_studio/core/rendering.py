"""Plain-text rendering of a paper and its answer key.

Papers contain questions only — no answer space is left, by design.
The answer key is rendered separately and lists MCQ answers only;
short and long questions are marked by teacher evaluation.
"""

from .catalog import chapters_of


def _section_total(items, default_marks, explicit_total=None):
    if explicit_total is not None:
        return explicit_total
    if items and isinstance(items[0], dict) and "marks" in items[0]:
        return sum(int(it.get("marks", default_marks)) for it in items)
    return len(items) * default_marks


def _marks_uniform(items, default_marks):
    if not items or not isinstance(items[0], dict):
        return True
    return all(int(it.get("marks", default_marks)) == default_marks for it in items)


def paper_text(p):
    """Paper ka print-ready text. Sirf questions — answer ki jagah NAHI hai."""
    lines = []
    lines.append(p["school"].upper())
    ver_suffix = (" [VERSION " + p["version_label"] + "]") if p.get("version_label") else ""
    lines.append(p["title"].upper() + ver_suffix)
    board_line = p["board"] + " | " + p["medium"]
    if p.get("exam_year"):
        board_line += " | " + str(p["exam_year"])
    lines.append(board_line)
    lines.append("Level: " + p["clsLabel"] + "    Subject: " +
                 p["subject"] + "    Total Marks: " + str(p["marks"]) +
                 "    Time: " + str(p["time"]) + " minutes" +
                 "    Passing Marks: " + str(p["passing"]) + "%")
    all_ch = chapters_of(p["cls"], p["subject"])
    if len(p["chapters"]) == len(all_ch) and len(all_ch) > 3:
        lines.append("Chapters: Full syllabus")
    else:
        lines.append("Chapters: " + ", ".join(p["chapters"]))
    lines.append("")
    lines.append("Student Name: ______________    Roll No: __________"
                 "    Date: __________")
    lines.append("")
    instructions = p.get("instructions") or (
        "Attempt all questions. Write neat and legible answers. "
        "Marks of each section are shown with it."
    )
    lines.append("Instructions: " + instructions)
    lines.append("")
    n = 1
    if p["mcqs"]:
        mcq_tot = _section_total(p["mcqs"], p["mcqMarks"], p.get("mcqTotalMarks"))
        uniform = _marks_uniform(p["mcqs"], p["mcqMarks"])
        header_marks = ("%d x %d = %d" % (len(p["mcqs"]), p["mcqMarks"], mcq_tot)) if uniform else ("%d marks" % mcq_tot)
        lines.append("SECTION A — MULTIPLE CHOICE QUESTIONS (%s)" % header_marks)
        for q in p["mcqs"]:
            suffix = "" if uniform else (" [%d marks]" % int(q.get("marks", p["mcqMarks"])))
            lines.append("%d. %s%s" % (n, q["text"], suffix))
            n += 1
            for i, o in enumerate(q["options"]):
                lines.append("    (%s) %s" % ("abcd"[i], o))
        lines.append("")
    rules = p.get("section_rules") or {}
    if p["shorts"]:
        short_items = p.get("short_items") or p["shorts"]
        s_rule = rules.get("short")
        short_tot = _section_total(short_items, p["shortMarks"], p.get("shortTotalMarks"))
        uniform = _marks_uniform(short_items, p["shortMarks"])
        if s_rule and not s_rule.get("compulsory", True):
            header_marks = "Attempt any %d of %d (%d x %d = %d)" % (
                s_rule["attempt_count"], len(p["shorts"]),
                s_rule["attempt_count"], s_rule["marks_each"], short_tot)
        else:
            header_marks = ("%d x %d = %d" % (len(p["shorts"]), p["shortMarks"], short_tot)) if uniform else ("%d marks" % short_tot)
        lines.append("SECTION B — SHORT QUESTIONS (%s)" % header_marks)
        for idx, q in enumerate(p["shorts"]):
            item_marks = short_items[idx].get("marks", p["shortMarks"]) if isinstance(short_items[idx], dict) else p["shortMarks"]
            suffix = "" if uniform else (" [%d marks]" % int(item_marks))
            lines.append("%d. %s%s" % (n, q, suffix))
            n += 1
        lines.append("")
    if p["longs"]:
        long_items = p.get("long_items") or p["longs"]
        l_rule = rules.get("long")
        long_tot = _section_total(long_items, p["longMarks"], p.get("longTotalMarks"))
        uniform = _marks_uniform(long_items, p["longMarks"])
        if l_rule and not l_rule.get("compulsory", True):
            header_marks = "Attempt any %d of %d (%d x %d = %d)" % (
                l_rule["attempt_count"], len(p["longs"]),
                l_rule["attempt_count"], l_rule["marks_each"], long_tot)
        else:
            header_marks = ("%d x %d = %d" % (len(p["longs"]), p["longMarks"], long_tot)) if uniform else ("%d marks" % long_tot)
        lines.append("SECTION C — LONG QUESTIONS (%s)" % header_marks)
        for idx, q in enumerate(p["longs"]):
            item_marks = long_items[idx].get("marks", p["longMarks"]) if isinstance(long_items[idx], dict) else p["longMarks"]
            suffix = "" if uniform else (" [%d marks]" % int(item_marks))
            lines.append("%d. %s%s" % (n, q, suffix))
            n += 1
        lines.append("")
    lines.append("Prepared with ITONIX Test Studio | by Itonix Solutions | edu.itonixsolutions.com | Practice assessment")
    lines.append("Teacher's Signature: ____________________    "
                 "Obtained Marks: ______ / " + str(p["marks"]))
    return "\n".join(lines)


def key_text(p):
    """Answer key ka text (sirf MCQs ki key; short/long teacher evaluation se)."""
    lines = []
    ver_tag = (" [VERSION " + p["version_label"] + "]") if p.get("version_label") else ""
    lines.append("ANSWER KEY" + ver_tag + " — " + p["title"] + " (" + p["clsLabel"] +
                 " — " + p["subject"] + ")")
    lines.append("")
    if p["mcqs"]:
        for i, q in enumerate(p["mcqs"]):
            letter = ""
            if q["answer"] in q["options"]:
                letter = "(%s) " % "ABCD"[q["options"].index(q["answer"])]
            lines.append("%d. %s  ->  %s%s" % (i + 1, q["text"], letter, q["answer"]))
    else:
        lines.append("No MCQs in this paper.")
    lines.append("")
    lines.append("Short and long questions: teacher evaluation required.")
    return "\n".join(lines)


def file_slug(p):
    raw = p["clsLabel"] + "-" + p["subject"] + "-Test"
    out = []
    prev_dash = False
    for ch in raw:
        if ch.isalnum():
            out.append(ch)
            prev_dash = False
        elif not prev_dash:
            out.append("-")
            prev_dash = True
    return "".join(out).strip("-")
