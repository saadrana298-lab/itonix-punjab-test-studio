"""Desktop (Tkinter) interface — the original windowed app.

Run it with::

    python -m punjab_test_studio
    # or
    pts

Tkinter ships with CPython; on a headless machine the entry point
falls back to the CLI automatically.
"""

from ..core import (boards_for, chapters_of, delete_saved, file_slug,
                    generate_paper, key_text, level_label, paper_text,
                    read_saved, save_test, save_text_file, subjects_of)
from ..core.constants import LEVEL_ORDER, PRESETS, PUNJAB_BOARDS


def run_gui():
    import tkinter as tk
    from tkinter import messagebox, scrolledtext

    state = {"paper": None, "showing_key": False}

    root = tk.Tk()
    root.title("Punjab Test Studio — Python")
    root.geometry("1180x760")

    left = tk.Frame(root, padx=10, pady=10)
    left.pack(side="left", fill="y")
    right = tk.Frame(root, padx=10, pady=10)
    right.pack(side="right", fill="both", expand=True)

    def row(label):
        tk.Label(left, text=label, anchor="w",
                 font=("TkDefaultFont", 10, "bold")).pack(
                     fill="x", pady=(8, 2))

    row("School name")
    school_e = tk.Entry(left, width=34)
    school_e.insert(0, "Punjab Test Studio")
    school_e.pack(fill="x")
    row("Test title")
    title_e = tk.Entry(left, width=34)
    title_e.insert(0, "Chapter Wise Assessment")
    title_e.pack(fill="x")
    row("Level")
    level_names = [level_label(c) for c in LEVEL_ORDER]
    level_var = tk.StringVar(value=level_names[0])
    level_menu = tk.OptionMenu(left, level_var, *level_names)
    level_menu.pack(fill="x")
    row("Board")
    board_var = tk.StringVar(value=PUNJAB_BOARDS[0])
    board_menu = tk.OptionMenu(left, board_var, *PUNJAB_BOARDS)
    board_menu.pack(fill="x")
    row("Medium")
    medium_var = tk.StringVar(value="English Medium")
    tk.OptionMenu(left, medium_var, "English Medium",
                  "Urdu Medium").pack(fill="x")
    row("Subject")
    subject_var = tk.StringVar(value="Mathematics")
    subject_menu = tk.OptionMenu(left, subject_var, "Mathematics")
    subject_menu.pack(fill="x")
    row("Chapters mode")
    mode_var = tk.StringVar(value="full")
    for val, lab in (("chapter", "Single chapter"),
                     ("multiple", "Multiple chapters"),
                     ("full", "Full syllabus")):
        tk.Radiobutton(left, text=lab, variable=mode_var,
                       value=val).pack(anchor="w")
    row("Chapters (multiple mode mein Ctrl+click se kai select "
        "karain)")
    chap_list = tk.Listbox(left, height=7, selectmode="extended",
                           exportselection=False)
    chap_list.pack(fill="x")

    counts = tk.Frame(left)
    counts.pack(fill="x", pady=(10, 0))
    fields = {}
    specs = [("mcq_count", "MCQs", 10), ("mcq_marks", "marks", 1),
             ("short_count", "Short", 10), ("short_marks", "marks", 2),
             ("long_count", "Long", 3), ("long_marks", "marks", 5),
             ("time", "Time (min)", 90), ("passing", "Passing %", 40)]
    for i, (key, lab, default) in enumerate(specs):
        cell = tk.Frame(counts)
        cell.grid(row=i // 2, column=i % 2, padx=3, pady=2,
                  sticky="w")
        tk.Label(cell, text=lab).pack(side="left")
        e = tk.Entry(cell, width=5)
        e.insert(0, str(default))
        e.pack(side="left")
        fields[key] = e
    shuffle_var = tk.BooleanVar(value=True)
    tk.Checkbutton(left, text="Shuffle MCQ options",
                   variable=shuffle_var).pack(anchor="w", pady=(6, 0))
    total_lbl = tk.Label(left, text="", font=("TkDefaultFont", 10,
                                              "bold"))
    total_lbl.pack(anchor="w", pady=(4, 0))

    def current_level():
        return LEVEL_ORDER[level_names.index(level_var.get())]

    def refresh_boards():
        menu = board_menu["menu"]
        menu.delete(0, "end")
        for b in boards_for(current_level()):
            menu.add_command(label=b,
                             command=lambda v=b: board_var.set(v))
        board_var.set(boards_for(current_level())[0])

    def refresh_subjects():
        subs = subjects_of(current_level())
        menu = subject_menu["menu"]
        menu.delete(0, "end")
        for s in subs:
            menu.add_command(label=s,
                             command=lambda v=s: subject_var.set(v))
        if subject_var.get() not in subs:
            subject_var.set(subs[0])
        refresh_boards()
        refresh_chapters()

    def refresh_chapters(*_):
        chap_list.delete(0, "end")
        for i, c in enumerate(chapters_of(current_level(),
                                          subject_var.get())):
            chap_list.insert("end", "%d. %s" % (i + 1, c))
        if chap_list.size():
            chap_list.selection_set(0)

    def update_total(*_):
        try:
            total = (int(fields["mcq_count"].get())
                     * int(fields["mcq_marks"].get())
                     + int(fields["short_count"].get())
                     * int(fields["short_marks"].get())
                     + int(fields["long_count"].get())
                     * int(fields["long_marks"].get()))
            total_lbl.config(text="Total marks: %d" % total)
        except ValueError:
            total_lbl.config(text="Total marks: —")

    for e in fields.values():
        e.bind("<KeyRelease>", update_total)
    subject_var.trace_add("write", refresh_chapters)
    level_var.trace_add("write", lambda *_: refresh_subjects())

    def selected_chapters():
        all_ch = chapters_of(current_level(), subject_var.get())
        mode = mode_var.get()
        if mode == "full":
            return list(all_ch)
        sel = [all_ch[i] for i in chap_list.curselection()]
        if mode == "chapter":
            return sel[:1]
        return sel

    def show_paper():
        p = state["paper"]
        preview.delete("1.0", "end")
        if p:
            preview.insert("1.0", key_text(p) if state["showing_key"]
                           else paper_text(p))

    def do_generate():
        try:
            vals = {k: int(e.get()) for k, e in fields.items()}
        except ValueError:
            messagebox.showerror("Error", "Counts aur marks numbers "
                                          "mein likhen.")
            return
        try:
            p = generate_paper(
                level=current_level(), subject=subject_var.get(),
                chapters=selected_chapters(),
                mcq_count=vals["mcq_count"],
                mcq_marks=vals["mcq_marks"],
                short_count=vals["short_count"],
                short_marks=vals["short_marks"],
                long_count=vals["long_count"],
                long_marks=vals["long_marks"],
                school=school_e.get().strip() or "Punjab Test Studio",
                title=title_e.get().strip()
                or "Chapter Wise Assessment",
                board=board_var.get(), medium=medium_var.get(),
                time_allowed=vals["time"], passing=vals["passing"],
                shuffle_options=shuffle_var.get())
        except ValueError as e:
            messagebox.showerror("Error", str(e))
            return
        state["paper"] = p
        state["showing_key"] = False
        key_btn.config(text="Show answer key")
        show_paper()
        if p["notes"]:
            messagebox.showinfo("Note", " ".join(p["notes"]))
        status.config(text="Paper tayyar — %d marks." % p["marks"])

    def apply_preset(name):
        mc, sc, lc = PRESETS[name]
        fields["mcq_count"].delete(0, "end")
        fields["mcq_count"].insert(0, str(mc))
        fields["short_count"].delete(0, "end")
        fields["short_count"].insert(0, str(sc))
        fields["long_count"].delete(0, "end")
        fields["long_count"].insert(0, str(lc))
        if name == "mcq" and fields["time"].get() == "90":
            fields["time"].delete(0, "end")
            fields["time"].insert(0, "60")
        if name == "long" and fields["time"].get() == "90":
            fields["time"].delete(0, "end")
            fields["time"].insert(0, "120")
        update_total()

    prow = tk.Frame(left)
    prow.pack(fill="x", pady=(10, 0))
    for name, lab in (("mixed", "Mixed"), ("mcq", "Only MCQs"),
                      ("short", "Only Short"), ("long", "Only Long")):
        tk.Button(prow, text=lab,
                  command=lambda n=name: apply_preset(n)).pack(
                      side="left", padx=2)
    tk.Button(left, text="Generate test paper",
              font=("TkDefaultFont", 11, "bold"),
              command=do_generate).pack(fill="x", pady=(10, 4))

    brow = tk.Frame(left)
    brow.pack(fill="x")
    key_btn = tk.Button(brow, text="Show answer key")
    key_btn.pack(side="left", padx=2)
    tk.Button(brow, text="Save test",
              command=lambda: (save_test(state["paper"])
                               if state["paper"] else None,
                               refresh_saved(),
                               status.config(text="Test save ho "
                                                  "gaya."))).pack(
                  side="left", padx=2)
    tk.Button(brow, text="Clear",
              command=lambda: (state.update(paper=None), show_paper(),
                               status.config(text=""))).pack(
                  side="left", padx=2)

    def toggle_key():
        if not state["paper"]:
            return
        state["showing_key"] = not state["showing_key"]
        key_btn.config(text="Hide answer key" if state["showing_key"]
                       else "Show answer key")
        show_paper()
    key_btn.config(command=toggle_key)

    drow = tk.Frame(left)
    drow.pack(fill="x", pady=(4, 0))
    tk.Button(drow, text="Download paper (.txt)",
              command=lambda: state["paper"] and save_text_file(
                  file_slug(state["paper"]) + ".txt",
                  paper_text(state["paper"]))).pack(side="left",
                                                     padx=2)
    tk.Button(drow, text="Download key (.txt)",
              command=lambda: state["paper"] and save_text_file(
                  file_slug(state["paper"]) + "-Answer-Key.txt",
                  key_text(state["paper"]))).pack(side="left", padx=2)
    tk.Button(drow, text="Copy paper",
              command=lambda: state["paper"] and (
                  root.clipboard_clear(),
                  root.clipboard_append(paper_text(state["paper"])),
                  status.config(text="Paper copy ho gaya."))).pack(
                      side="left", padx=2)

    row("Saved tests")
    saved_list = tk.Listbox(left, height=5, exportselection=False)
    saved_list.pack(fill="x")

    def refresh_saved():
        saved_list.delete(0, "end")
        for item in read_saved():
            pp = item["paper"]
            saved_list.insert("end", "%s — %s (%s marks)"
                              % (pp["clsLabel"], pp["subject"],
                                 pp["marks"]))

    srow = tk.Frame(left)
    srow.pack(fill="x", pady=(4, 0))

    def load_saved():
        sel = saved_list.curselection()
        if not sel:
            return
        saved = read_saved()
        state["paper"] = saved[sel[0]]["paper"]
        state["showing_key"] = False
        key_btn.config(text="Show answer key")
        show_paper()
        status.config(text="Saved test load ho gaya.")

    def del_saved():
        sel = saved_list.curselection()
        if sel and delete_saved(sel[0]):
            refresh_saved()
    tk.Button(srow, text="Load", command=load_saved).pack(side="left",
                                                          padx=2)
    tk.Button(srow, text="Delete", command=del_saved).pack(side="left",
                                                           padx=2)

    tk.Label(right, text="Paper preview — print karne ke liye "
                         "Download (.txt) karke file print karain, "
                         "ya Copy karke Word mein paste karain.",
             anchor="w").pack(fill="x")
    preview = scrolledtext.ScrolledText(right, wrap="word",
                                        font=("Consolas", 11))
    preview.pack(fill="both", expand=True, pady=(6, 4))
    preview.insert("1.0", "Abhi koi paper nahi bana. Left side se "
                          "level, subject aur chapters select kar ke "
                          "“Generate test paper” dabain.")
    status = tk.Label(right, text="", anchor="w")
    status.pack(fill="x")

    refresh_subjects()
    refresh_saved()
    update_total()
    root.mainloop()
