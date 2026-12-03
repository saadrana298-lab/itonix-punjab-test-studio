"""Plain-text rendering of a paper and its answer key.

Papers contain questions only — no answer space is left, by design.
The answer key is rendered separately and lists MCQ answers only;
short and long questions are marked by teacher evaluation.
"""

from .catalog import chapters_of


def paper_text(p):
    """Paper ka print-ready text. Sirf questions — answer ki jagah
    NAHI hai (user ki hidayat ke mutabiq)."""
    lines = []
    lines.append(p["school"].upper())
    lines.append(p["title"].upper())
    lines.append(p["board"] + " | " + p["medium"])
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
    lines.append("Instructions: Attempt all questions. Write neat "
                 "and legible answers. Marks of each section are "
                 "shown with it.")
    lines.append("")
    n = 1
    if p["mcqs"]:
        lines.append("SECTION A — MULTIPLE CHOICE QUESTIONS (%d x %d "
                     "= %d)" % (len(p["mcqs"]), p["mcqMarks"],
                                len(p["mcqs"]) * p["mcqMarks"]))
        for q in p["mcqs"]:
            lines.append("%d. %s" % (n, q["text"]))
            n += 1
            for i, o in enumerate(q["options"]):
                lines.append("    (%s) %s" % ("abcd"[i], o))
        lines.append("")
    if p["shorts"]:
        lines.append("SECTION B — SHORT QUESTIONS (%d x %d = %d)"
                     % (len(p["shorts"]), p["shortMarks"],
                        len(p["shorts"]) * p["shortMarks"]))
        for q in p["shorts"]:
            lines.append("%d. %s" % (n, q))
            n += 1
        lines.append("")
    if p["longs"]:
        lines.append("SECTION C — LONG QUESTIONS (%d x %d = %d)"
                     % (len(p["longs"]), p["longMarks"],
                        len(p["longs"]) * p["longMarks"]))
        for q in p["longs"]:
            lines.append("%d. %s" % (n, q))
            n += 1
        lines.append("")
    lines.append("Prepared with Itonix Solutions | itonixsolutions.com | Practice assessment")
    lines.append("Teacher's Signature: ____________________    "
                 "Obtained Marks: ______ / " + str(p["marks"]))
    return "\n".join(lines)


def key_text(p):
    """Answer key ka text (sirf MCQs ki key; short/long teacher
    evaluation se check hote hain — bilkul HTML version ki tarah)."""
    lines = []
    lines.append("ANSWER KEY — " + p["title"] + " (" + p["clsLabel"] +
                 " — " + p["subject"] + ")")
    lines.append("")
    if p["mcqs"]:
        for i, q in enumerate(p["mcqs"]):
            lines.append("%d. %s  ->  %s" % (i + 1, q["text"],
                                             q["answer"]))
    else:
        lines.append("No MCQs in this paper.")
    lines.append("")
    lines.append("Short and long questions: teacher evaluation "
                 "required.")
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
