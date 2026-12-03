"""Paper engine: pool filling and paper assembly.

``generate_paper`` is the public entry point of the whole product;
the web app, the CLI, the desktop GUI and the notebook all call it.
"""

import random

from .catalog import (boards_for, chapters_of, level_label,
                      subjects_of)
from .constants import LEVEL_ORDER
from .data import SYLLABUS
from .generators import (def_longs, def_mcqs, def_shorts,
                         gen_maths_long, gen_maths_mcq, gen_maths_short,
                         gen_stats_short, get_questions)
from .helpers import base_subject, is_maths_like, pick_r, shuffled


def fill_pool(pool, seen_m, seen_s, seen_l, subject, cls, want,
              chapters):
    """Pool ko mangi gayi tadad tak fresh sawalon se bhar do.

    want = {"mcq": n, "short": n, "long": n}
    Maths/Statistics: naye numbers wale sawal. Baqi subjects:
    definition bank + templates. Aakhri sahara: chapter-based sawal,
    taake count kabhi adhoora na rahe.
    """
    b = base_subject(subject)
    if is_maths_like(subject):
        tries = 0
        while len(pool["mcq"]) < want["mcq"] and tries < 900:
            tries += 1
            q = gen_maths_mcq(cls)
            if q and q[0] not in seen_m:
                seen_m.add(q[0])
                pool["mcq"].append(q)
        tries = 0
        while len(pool["short"]) < want["short"] and tries < 900:
            tries += 1
            if b == "Statistics" and random.random() < 0.5:
                s = gen_stats_short()
            else:
                s = gen_maths_short()
            if s not in seen_s:
                seen_s.add(s)
                pool["short"].append(s)
        tries = 0
        while len(pool["long"]) < want["long"] and tries < 900:
            tries += 1
            l = gen_maths_long()
            if l not in seen_l:
                seen_l.add(l)
                pool["long"].append(l)
        if b == "Statistics":
            for x in def_mcqs(subject):
                if len(pool["mcq"]) < want["mcq"] and x[0] not in seen_m:
                    seen_m.add(x[0])
                    pool["mcq"].append(x)
            for x in def_shorts(subject):
                if len(pool["short"]) < want["short"] and x not in seen_s:
                    seen_s.add(x)
                    pool["short"].append(x)
            for x in def_longs(subject):
                if len(pool["long"]) < want["long"] and x not in seen_l:
                    seen_l.add(x)
                    pool["long"].append(x)
        return
    for x in shuffled(def_mcqs(subject)):
        if len(pool["mcq"]) < want["mcq"] and x[0] not in seen_m:
            seen_m.add(x[0])
            pool["mcq"].append(x)
    for x in shuffled(def_shorts(subject)):
        if len(pool["short"]) < want["short"] and x not in seen_s:
            seen_s.add(x)
            pool["short"].append(x)
    for x in shuffled(def_longs(subject)):
        if len(pool["long"]) < want["long"] and x not in seen_l:
            seen_l.add(x)
            pool["long"].append(x)
    tries = 0
    chaps = list(chapters) if chapters else [subject]
    while (len(pool["short"]) < want["short"]
           or len(pool["long"]) < want["long"]
           or len(pool["mcq"]) < want["mcq"]) and tries < 400:
        tries += 1
        ch = pick_r(chaps)
        sv = ("Explain the main ideas of " + ch + " (point " +
              str(tries) + "): give a definition, two key points and "
              "one example.")
        if len(pool["short"]) < want["short"] and sv not in seen_s:
            seen_s.add(sv)
            pool["short"].append(sv)
            continue
        lv = ("Write a detailed answer on " + ch + " (aspect " +
              str(tries) + "): cover the main concepts, explain them "
              "with examples, and conclude with its importance.")
        if len(pool["long"]) < want["long"] and lv not in seen_l:
            seen_l.add(lv)
            pool["long"].append(lv)
            continue
        mtxt = ("Which of the following statements about " + ch +
                " is correct?")
        if len(pool["mcq"]) < want["mcq"] and (mtxt + str(tries)) not in seen_m:
            seen_m.add(mtxt + str(tries))
            pool["mcq"].append(
                [mtxt + " (Set " + str(tries) + ")",
                 ["The main ideas of the chapter, as taught in class",
                  "An unrelated statement",
                  "The opposite of the chapter's main idea",
                  "None of the above"],
                 "The main ideas of the chapter, as taught in class"])


def generate_paper(level="9", subject="Mathematics", chapters=None,
                   mcq_count=10, mcq_marks=1,
                   short_count=10, short_marks=2,
                   long_count=3, long_marks=5,
                   school="Punjab Test Studio",
                   title="Chapter Wise Assessment",
                   board=None, medium="English Medium",
                   time_allowed=90, passing=40,
                   shuffle_options=True):
    """Ek mukammal test paper banata hai aur dict wapas karta hai.

    chapters=None  -> full syllabus (saare chapters)
    chapters=[]    -> error
    Sirf MCQs ke liye:  short_count=0, long_count=0 rakhen.
    Sirf Short ke liye: mcq_count=0, long_count=0 rakhen.
    Sirf Long ke liye:  mcq_count=0, short_count=0 rakhen.
    Paper mein sirf questions hote hain — answers ki jagah nahi.
    """
    if level not in SYLLABUS:
        raise ValueError("Unknown level: %r (choose from %s)"
                         % (level, ", ".join(LEVEL_ORDER)))
    if subject not in SYLLABUS[level]:
        raise ValueError("Subject %r is not available for %s. "
                         "Available: %s"
                         % (subject, level_label(level),
                            ", ".join(subjects_of(level))))
    for field, value in (("school", school), ("title", title), ("board", board), ("medium", medium)):
        if value is not None and (not isinstance(value, str) or len(value) > 160):
            raise ValueError(field + " must be text of at most 160 characters.")
    if chapters is not None and (not isinstance(chapters, (list, tuple)) or len(chapters) > 100 or any(not isinstance(c, str) for c in chapters)):
        raise ValueError("Chapters must be a list of chapter names.")
    all_chapters = chapters_of(level, subject)
    if chapters is None:
        chapters = list(all_chapters)
    chapters = list(dict.fromkeys(chapters))
    if any(ch not in all_chapters for ch in chapters):
        raise ValueError("Choose chapters from the selected subject syllabus.")
    if not chapters:
        raise ValueError("Please select at least one chapter.")
    for name, val in (("mcq_count", mcq_count),
                      ("short_count", short_count),
                      ("long_count", long_count)):
        if not isinstance(val, int) or val < 0:
            raise ValueError(name + " must be 0 or more.")
    for name, val in (("mcq_marks", mcq_marks),
                      ("short_marks", short_marks),
                      ("long_marks", long_marks)):
        if not isinstance(val, int) or val < 1 or val > 100:
            raise ValueError(name + " must be at least 1.")
    if mcq_count > 100 or short_count > 100:
        raise ValueError("MCQs / short questions ki limit 100 hai.")
    if long_count > 40:
        raise ValueError("Long questions ki limit 40 hai.")
    if mcq_count + short_count + long_count == 0:
        raise ValueError("Please ask for at least one question.")
    if not isinstance(time_allowed, int) or time_allowed < 1 or time_allowed > 600:
        raise ValueError("Time allowed must be at least 1 minute.")
    if not isinstance(passing, int) or passing < 1 or passing > 100:
        raise ValueError("Passing marks must be between 1 and 100%.")
    if board is None:
        board = boards_for(level)[0]

    pool = {"mcq": [], "short": [], "long": []}
    seen_m, seen_s, seen_l = set(), set(), set()
    for ch in chapters:
        b = get_questions(subject, ch, level)
        for q in b["mcq"]:
            if q[0] not in seen_m:
                seen_m.add(q[0])
                pool["mcq"].append(q)
        for q in b["short"]:
            if q not in seen_s:
                seen_s.add(q)
                pool["short"].append(q)
        for q in b["long"]:
            if q not in seen_l:
                seen_l.add(q)
                pool["long"].append(q)

    want = {"mcq": mcq_count, "short": short_count, "long": long_count}
    fill_pool(pool, seen_m, seen_s, seen_l, subject, level, want,
              chapters)

    picked_mcqs = []
    for q in shuffled(pool["mcq"])[:mcq_count]:
        opts = shuffled(q[1]) if shuffle_options else list(q[1])
        picked_mcqs.append({"text": q[0], "options": opts,
                            "answer": q[2]})
    shorts = shuffled(pool["short"])[:short_count]
    longs = shuffled(pool["long"])[:long_count]

    paper = {
        "school": school or "Punjab Test Studio",
        "title": title or "Chapter Wise Assessment",
        "board": board,
        "medium": medium,
        "cls": level,
        "clsLabel": level_label(level),
        "subject": subject,
        "chapters": chapters,
        "mcqs": picked_mcqs,
        "shorts": shorts,
        "longs": longs,
        "mcqMarks": mcq_marks,
        "shortMarks": short_marks,
        "longMarks": long_marks,
        "time": time_allowed,
        "passing": passing,
        "notes": ["Practice assessment: review questions, chapter coverage and marking against the current board scheme before use. Generated fallback questions may be included."],
    }
    paper["marks"] = (len(picked_mcqs) * mcq_marks
                      + len(shorts) * short_marks
                      + len(longs) * long_marks)
    if len(picked_mcqs) < mcq_count:
        paper["notes"].append(
            "Only %d MCQs are in the bank for %s, so the paper has "
            "%d of the %d requested."
            % (len(pool["mcq"]), subject, len(picked_mcqs), mcq_count))
    if len(shorts) < short_count:
        paper["notes"].append(
            "Only %d short questions are in the bank, so the paper "
            "has %d of the %d requested."
            % (len(pool["short"]), len(shorts), short_count))
    if len(longs) < long_count:
        paper["notes"].append(
            "Only %d long questions are in the bank, so the paper "
            "has %d of the %d requested."
            % (len(pool["long"]), len(longs), long_count))
    return paper
