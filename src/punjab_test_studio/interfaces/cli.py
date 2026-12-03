"""Terminal (CLI) interface — the original interactive console.

Run it with::

    python -m punjab_test_studio --cli
    # or
    pts --cli
"""

from ..core import (chapters_of, delete_saved, file_slug,
                    generate_paper, key_text, level_label, paper_text,
                    read_saved, save_test, save_text_file, subjects_of)
from ..core.constants import LEVEL_ORDER, PRESETS


def _ask(prompt, default=None):
    try:
        v = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nAllah Hafiz!")
        raise SystemExit(0)
    return v if v else default


def _ask_int(prompt, default):
    v = _ask(prompt + " [%s]: " % default, None)
    if v is None:
        return default
    try:
        return int(v)
    except ValueError:
        print("  Ghalat number — default use ho raha hai:", default)
        return default


def _pick(prompt, options):
    print(prompt)
    for i, o in enumerate(options):
        print("  %d) %s" % (i + 1, o))
    while True:
        v = _ask("Number likhen: ")
        if v is None:
            return 0
        try:
            n = int(v)
            if 1 <= n <= len(options):
                return n - 1
        except ValueError:
            pass
        print("  Mehribani karke 1 se %d ke darmiyan number likhen."
              % len(options))


def run_cli():
    print("=" * 62)
    print("  PUNJAB TEST STUDIO — Python (CLI)")
    print("  Levels: Class 9, 10, 11, 12, ICS 1, ICS 2, O Level,")
    print("          IGCSE, A Level — Unlimited bank")
    print("=" * 62)
    paper = None
    while True:
        print("\n--- MENU ---")
        print("  1) Naya paper banana")
        print("  2) Paper dekhna (print)")
        print("  3) Answer key dekhna")
        print("  4) Paper .txt download (save) karna")
        print("  5) Answer key .txt save karna")
        print("  6) Test save karna")
        print("  7) Saved tests (list / load / delete)")
        print("  0) Band karna (exit)")
        choice = _ask("Choice: ", "0")
        if choice == "0":
            print("Allah Hafiz!")
            return
        if choice == "1":
            li = _pick("\nLevel choose karain:", 
                       [level_label(c) for c in LEVEL_ORDER])
            level = LEVEL_ORDER[li]
            si = _pick("Subject choose karain:", subjects_of(level))
            subject = subjects_of(level)[si]
            chaps = chapters_of(level, subject)
            print("Chapters mode:")
            print("  1) Single chapter")
            print("  2) Multiple chapters (comma se numbers)")
            print("  3) Full syllabus")
            mode = _ask("Mode [3]: ", "3")
            if mode == "1":
                ci = _pick("Chapter choose karain:", chaps)
                chosen = [chaps[ci]]
            elif mode == "2":
                for i, c in enumerate(chaps):
                    print("  %d) %s" % (i + 1, c))
                raw = _ask("Numbers comma se likhen (e.g. 1,3,5): ",
                           "1")
                chosen = []
                for tok in raw.split(","):
                    tok = tok.strip()
                    if tok.isdigit() and 1 <= int(tok) <= len(chaps):
                        chosen.append(chaps[int(tok) - 1])
                if not chosen:
                    chosen = [chaps[0]]
            else:
                chosen = list(chaps)
            print("Paper type:")
            print("  1) Mixed (10 MCQ, 10 Short, 3 Long)")
            print("  2) Only MCQs (25)")
            print("  3) Only Short (25)")
            print("  4) Only Long (8)")
            print("  5) Custom counts")
            ptype = _ask("Type [1]: ", "1")
            if ptype in ("2", "3", "4"):
                key = {"2": "mcq", "3": "short", "4": "long"}[ptype]
                mc, sc, lc = PRESETS[key]
            elif ptype == "5":
                mc = _ask_int("MCQs kitne?", 10)
                sc = _ask_int("Short kitne?", 10)
                lc = _ask_int("Long kitne?", 3)
            else:
                mc, sc, lc = PRESETS["mixed"]
            mm = _ask_int("Har MCQ ke marks?", 1)
            sm = _ask_int("Har Short ke marks?", 2)
            lm = _ask_int("Har Long ke marks?", 5)
            tm = _ask_int("Time allowed (minutes)?", 90)
            ps = _ask_int("Passing marks (%)?", 40)
            try:
                paper = generate_paper(
                    level=level, subject=subject, chapters=chosen,
                    mcq_count=mc, mcq_marks=mm, short_count=sc,
                    short_marks=sm, long_count=lc, long_marks=lm,
                    time_allowed=tm, passing=ps)
            except ValueError as e:
                print("ERROR:", e)
                paper = None
                continue
            for note in paper["notes"]:
                print("NOTE:", note)
            print("\nPaper tayyar hai — %d marks, %d sawal. "
                  "Menu se 2 dabaa kar dekhen."
                  % (paper["marks"],
                     len(paper["mcqs"]) + len(paper["shorts"])
                     + len(paper["longs"])))
            continue
        if paper is None and choice in ("2", "3", "4", "5", "6"):
            print("Pehle menu 1 se paper banain.")
            continue
        if choice == "2":
            print("\n" + paper_text(paper))
        elif choice == "3":
            print("\n" + key_text(paper))
        elif choice == "4":
            fn = save_text_file(file_slug(paper) + ".txt",
                                paper_text(paper))
            print("Save ho gaya:", fn)
        elif choice == "5":
            fn = save_text_file(file_slug(paper) + "-Answer-Key.txt",
                                key_text(paper))
            print("Save ho gaya:", fn)
        elif choice == "6":
            print("Save ho gaya." if save_test(paper)
                  else "Save nahi ho saka.")
        elif choice == "7":
            saved = read_saved()
            if not saved:
                print("Koi saved test nahi hai.")
                continue
            for i, item in enumerate(saved):
                pp = item["paper"]
                print("  %d) %s — %s (%s marks)"
                      % (i + 1, pp["clsLabel"], pp["subject"],
                         pp["marks"]))
            act = _ask("Load ke liye L<number>, delete ke liye "
                       "D<number>, warna Enter: ", "")
            if len(act) >= 2 and act[1:].isdigit():
                idx = int(act[1:]) - 1
                if act[0].upper() == "L" and 0 <= idx < len(saved):
                    paper = saved[idx]["paper"]
                    print("Load ho gaya. Menu 2 se dekhen.")
                elif act[0].upper() == "D":
                    print("Delete ho gaya." if delete_saved(idx)
                          else "Delete nahi ho saka.")
        else:
            print("Ghalat choice.")
