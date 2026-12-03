"""Question generators and bank lookups.

Two sources of questions:
  * curated banks (``get_questions``) stored as JSON in the data
    package, and
  * procedural generators — fresh-number Mathematics / Statistics
    problems and definition-bank questions for the other subjects.
    These are what make the bank effectively unlimited.
"""

import random

from .books import custom_bank_for
from .data import BANK_ALIAS, LEVEL_BANK, QUESTION_BANK, SUBJECT_DEFS
from .helpers import base_subject, is_urdu_bank, pick_r, ri, shuffled


def get_questions(subject, chapter, cls):
    """Level bank pehle, phir alias, phir shared bank (HTML jaisa)."""
    key = cls + "|" + subject
    bank = LEVEL_BANK.get(key)
    if not bank and key in BANK_ALIAS:
        target = BANK_ALIAS[key]
        bank = LEVEL_BANK.get(target) or QUESTION_BANK.get(target)
    if not bank:
        bank = QUESTION_BANK.get(subject)
    if bank:
        # Admin Panel se manually add kiye gaye sawal sab se pehle
        # merge hote hain — wo bhi isi bank ka hissa hain.
        custom = custom_bank_for(cls, subject)
        if custom["mcq"] or custom["short"] or custom["long"]:
            merged = {"mcq": list(custom["mcq"]),
                      "short": list(custom["short"]),
                      "long": list(custom["long"])}
            seen = {q[0] for q in merged["mcq"]}
            for q in bank.get("mcq", []):
                if q[0] not in seen:
                    merged["mcq"].append(q)
            for kind in ("short", "long"):
                seen = set(merged[kind])
                for q in bank.get(kind, []):
                    if q not in seen:
                        merged[kind].append(q)
            return merged
        return bank
    # Kisi subject ka bank na ho to chapter-based general sawal
    custom = custom_bank_for(cls, subject)
    if custom["mcq"] or custom["short"] or custom["long"]:
        return custom
    return {
        "mcq": [
            ["Choose the correct answer related to " + chapter + ":",
             ["Option A", "Option B", "Option C", "Option D"], "Option A"],
            ["Select the most appropriate statement about " + chapter + ":",
             ["Statement A", "Statement B", "Statement C", "Statement D"],
             "Statement A"],
        ],
        "short": [
            "Explain the main concept of " + chapter + ".",
            "Write five important points about " + chapter + ".",
            "Define the important terms of " + chapter + ".",
            "Explain the importance of " + chapter + ".",
            "Write a short note on " + chapter + ".",
        ],
        "long": [
            "Explain " + chapter + " in detail with examples.",
            "Discuss the main concepts and importance of " + chapter + ".",
        ],
    }


def def_mcqs(subject):
    defs = SUBJECT_DEFS.get(base_subject(subject))
    if not defs:
        return []
    ur = is_urdu_bank(subject)
    out = []
    for i, d in enumerate(defs):
        others = shuffled([o[1] for j, o in enumerate(defs) if j != i])[:3]
        q = (d[0] + " سے کیا مراد ہے؟") if ur else \
            ("Which of the following best defines " + d[0] + "?")
        out.append([q, shuffled([d[1]] + others), d[1]])
        others2 = shuffled([o[0] for j, o in enumerate(defs) if j != i])[:3]
        q2 = ("’’" + d[1] + "‘‘ یہ تعریف کس کی ہے؟") if ur else \
            ("“" + d[1] + "” — this is the definition of:")
        out.append([q2, shuffled([d[0]] + others2), d[0]])
    return out


def def_shorts(subject):
    defs = SUBJECT_DEFS.get(base_subject(subject))
    if not defs:
        return []
    ur = is_urdu_bank(subject)
    out = []
    for d in defs:
        if ur:
            out.append(d[0] + " کی تعریف کریں اور ایک مثال دیں۔")
            out.append(d[0] + " پر مختصر نوٹ لکھیں۔")
        else:
            out.append("Define " + d[0] + " and give one suitable example.")
            out.append("Write any four important points about " + d[0] + ".")
            out.append("Explain " + d[0] + " in your own words.")
            out.append("What is the importance of " + d[0] +
                       "? Explain briefly.")
    for i in range(len(defs)):
        for j in range(len(defs)):
            if i == j:
                continue
            if ur:
                out.append(defs[i][0] + " اور " + defs[j][0] +
                           " میں فرق واضح کریں۔")
            else:
                out.append("Differentiate between " + defs[i][0] +
                           " and " + defs[j][0] + ".")
    return out


def def_longs(subject):
    defs = SUBJECT_DEFS.get(base_subject(subject))
    if not defs:
        return []
    ur = is_urdu_bank(subject)
    out = []
    for d in defs:
        if ur:
            out.append(d[0] + " پر تفصیلی نوٹ لکھیں، تعریف، اہم نکات "
                              "اور مثالیں شامل کریں۔")
            out.append(d[0] + " کی تفصیل بیان کریں اور اس کی اہمیت "
                              "واضح کریں۔")
        else:
            out.append("Write a detailed note on " + d[0] + ", covering "
                       "its definition, main features and importance, "
                       "with suitable examples.")
            out.append("Explain " + d[0] + " in detail and describe "
                       "its importance with examples.")
    for i in range(0, len(defs), 2):
        a = defs[i]
        b = defs[(i + 1) % len(defs)]
        if ur:
            out.append(a[0] + " اور " + b[0] + " کا تفصیلی موازنہ کریں "
                              "اور ہر ایک کی مثالیں دیں۔")
        else:
            out.append("Compare " + a[0] + " and " + b[0] + " in detail, "
                       "giving suitable examples of each.")
    return out


def num_opts(ans, spread=6):
    opts = [str(ans)]
    seen = {ans}
    tries = 0
    while len(opts) < 4 and tries < 60:
        tries += 1
        d = ri(1, spread) * (1 if random.random() < 0.5 else -1)
        v = ans + d
        if v != ans and v not in seen:
            seen.add(v)
            opts.append(str(v))
    while len(opts) < 4:
        opts.append(str(ans + len(opts) + 2))
    return shuffled(opts)


def gen_maths_mcq(cls):
    senior = cls in ("12", "ics2", "alevel")
    mid = (cls in ("11", "ics1")) or senior
    top = 15 if senior else (12 if mid else 11)
    t = ri(0, top)
    if t == 0:
        a, b = ri(6, 60), ri(6, 60)
        ans = a + b
        return ["The value of %d + %d is:" % (a, b), num_opts(ans, 10),
                str(ans)]
    if t == 1:
        a, b = ri(3, 15), ri(2, 9)
        ans = a * b
        return ["%d × %d equals:" % (a, b), num_opts(ans, 12), str(ans)]
    if t == 2:
        a = ri(2, 12)
        ans = a * a
        return ["The value of %d² is:" % a, num_opts(ans, 10), str(ans)]
    if t == 3:
        a, b = ri(2, 9), ri(2, 12)
        return ["Solving %dx = %d gives x =" % (a, a * b),
                num_opts(b, 5), str(b)]
    if t == 4:
        a = ri(2, 20) * 5
        b = pick_r([10, 20, 25, 40, 50, 60, 80])
        ans = a * b // 100
        return ["%d%% of %d is:" % (b, a), num_opts(ans, 8), str(ans)]
    if t == 5:
        v = [ri(2, 20), ri(2, 20), ri(2, 20), ri(2, 20)]
        total = sum(v)
        if total % 4 != 0:
            return gen_maths_mcq(cls)
        ans = total // 4
        return ["The mean of " + ", ".join(str(x) for x in v) + " is:",
                num_opts(ans, 5), str(ans)]
    if t == 6:
        a, b = ri(3, 15), ri(3, 15)
        ans = 2 * (a + b)
        opts = [x + " cm" for x in num_opts(ans, 10)]
        return ["A rectangle has length %d cm and width %d cm. "
                "Its perimeter is:" % (a, b), opts, str(ans) + " cm"]
    if t == 7:
        a, b = ri(2, 12), ri(2, 6)
        return ["If x = %d, the value of x^%d ÷ x^%d is:" % (a, b, b - 1),
                num_opts(a, 5), str(a)]
    if t == 8:
        a = ri(2, 15)
        ans = a * a
        return ["√%d equals:" % ans, num_opts(a, 4), str(a)]
    if t == 9:
        a, b = ri(2, 9), ri(2, 9)
        ans = ri(2, 5)
        c = a + b * ans
        return ["Solving %d + %dx = %d gives x =" % (a, b, c),
                num_opts(ans, 5), str(ans)]
    if t == 10:
        a, b = ri(2, 12), ri(3, 12)
        if (a * b) % 2 != 0:
            return gen_maths_mcq(cls)
        ans = a * b // 2
        opts = [x + " cm²" for x in num_opts(ans, 8)]
        return ["The area of a triangle with base %d cm and height "
                "%d cm is:" % (a, b), opts, str(ans) + " cm²"]
    if t == 11:
        a, b = ri(2, 9), ri(10, 90)
        ans = a * b
        return ["If a fair price of one item is Rs %d, the cost of "
                "%d items is Rs:" % (b, a), num_opts(ans, 40), str(ans)]
    if t == 12 and mid:
        a, b = ri(2, 10), ri(1, 10)
        ans = a + 9 * b
        return ["The 10th term of the A.P. %d, %d, %d, … is:"
                % (a, a + b, a + 2 * b), num_opts(ans, 12), str(ans)]
    if t == 13 and senior:
        a = ri(2, 6)
        ans = "%dx^%d" % (a, a - 1)
        o1 = "%dx^%d" % (a + 1, a - 1)
        o2 = "x^%d" % a
        o3 = "%dx^%d" % (a, a)
        return ["d/dx (x^%d) equals:" % a, shuffled([ans, o1, o2, o3]), ans]
    if t == 14 and senior:
        a = ri(1, 5)
        cor = "1/%d" % (a + 1)
        return ["∫ from 0 to 1 of x^%d dx equals:" % a,
                shuffled([cor, "1/%d" % (a + 2), str(a + 1), "0"]), cor]
    if t == 15 and senior:
        a = ri(2, 9)
        ans = a * a + 1
        return ["If f(x) = x² + 1, then f(%d) =" % a,
                num_opts(ans, 10), str(ans)]
    a, b = ri(4, 40), ri(4, 40)
    ans = a * b
    return ["%d × %d equals:" % (a, b), num_opts(ans, 30), str(ans)]


def gen_maths_short():
    t = ri(0, 13)
    if t == 0:
        a, b, c = ri(2, 9), ri(3, 30), ri(2, 9)
        return ("Solve the equation %dx + %d = %dx + %d."
                % (a, b, c, b + ri(4, 30)))
    if t == 1:
        return ("Find the area and perimeter of a rectangle of length "
                "%d cm and width %d cm." % (ri(4, 20), ri(4, 20)))
    if t == 2:
        vals = ", ".join(str(ri(3, 30)) for _ in range(5))
        return "Find the mean and median of " + vals + "."
    if t == 3:
        a = ri(200, 900)
        b = a + ri(50, 400)
        return ("An article is bought for Rs %d and sold for Rs %d. "
                "Find the profit and the profit percentage." % (a, b))
    if t == 4:
        return ("Calculate the simple interest on Rs %d at %d%% per "
                "annum for %d years."
                % (ri(1000, 9000), pick_r([4, 5, 6, 8, 10]), ri(2, 5)))
    if t == 5:
        b = ri(2, 9)
        return ("Simplify (%dx + %d) + (%dx − %d) and evaluate it "
                "for x = 2." % (ri(2, 9), b, ri(2, 9), ri(1, b)))
    if t == 6:
        a = ri(3, 12)
        return ("Find the next two terms of the sequence %d, %d, %d, "
                "%d, … and state the rule." % (a, a * 2, a * 4, a * 8))
    if t == 7:
        return ("A right-angled triangle has legs %d cm and %d cm. "
                "Find the length of the hypotenuse."
                % (ri(3, 10), ri(3, 10)))
    if t == 8:
        return ("A bag contains %d red and %d blue balls. Find the "
                "probability of picking (i) a red ball, (ii) a blue ball."
                % (ri(2, 8), ri(3, 9)))
    if t == 9:
        a = ri(2, 12)
        return ("Express %d as a percentage of %d, showing your working."
                % (a * 25, a * 100))
    if t == 10:
        return ("Expand and simplify (x + %d)(x + %d)."
                % (ri(2, 9), ri(2, 9)))
    if t == 11:
        b = ri(2, 6)
        return ("A vehicle covers %d km in %d hours. Find its average "
                "speed in km/h and in m/s." % (ri(40, 300) * b, b))
    if t == 12:
        a = ri(2, 12)
        return ("Find the value of %d³ − %d² + %d." % (a, a, ri(2, 20)))
    a, b = ri(5, 50), ri(5, 50)
    return ("The sum of two numbers is %d and one number is %d. Find "
            "the other number and their product." % (a + b, a))


def gen_maths_long():
    t = ri(0, 7)
    if t == 0:
        return ("A rectangular field is %d m long and %d m wide. Find "
                "(i) its area, (ii) its perimeter, (iii) the cost of "
                "fencing it at Rs %d per metre."
                % (ri(10, 30), ri(8, 20), ri(80, 200)))
    if t == 1:
        a = ri(2, 6)
        rhs = a * ri(2, 6) + ri(1, 9)
        return ("Solve the simultaneous equations %dx + y = %d and "
                "x − y = %d, and verify your solution by substitution."
                % (a, rhs, ri(1, 8)))
    if t == 2:
        return ("The price of an item is Rs %d. A discount of %d%% is "
                "given, and then 5%% tax is charged on the reduced "
                "price. Find the amount a customer finally pays, "
                "showing all working."
                % (ri(10000, 30000), pick_r([10, 12, 15, 20])))
    if t == 3:
        vals = ", ".join(str(ri(5, 30)) for _ in range(8))
        return ("The marks of 8 students are " + vals + ". Prepare a "
                "frequency table where needed and find the mean, "
                "median and mode.")
    if t == 4:
        a = ri(3, 9)
        lad = a + ri(2, 8) + ri(2, 6)
        return ("A ladder %d m long leans against a wall with its foot "
                "%d m from the wall. Find how high up the wall the "
                "ladder reaches, and the angle the ladder makes with "
                "the ground (to the nearest degree)." % (lad, a))
    if t == 5:
        a = ri(4, 10)
        return ("A fair die is thrown %d times. (i) What is the "
                "expected number of times a six appears? (ii) If a six "
                "actually appears %d times, find the experimental "
                "probability of a six and comment on the result."
                % (a * 100, a * 12))
    if t == 6:
        a = ri(2, 8)
        return ("Prove that (a + b)² = a² + 2ab + b² using an algebraic "
                "or geometric argument, and use the identity to "
                "calculate %d²." % (100 + a))
    a = ri(500, 2000)
    b = pick_r([5, 6, 8, 10])
    return ("Rs %d is invested at %d%% per annum simple interest. "
            "(i) Find the interest earned in 3 years. (ii) Find the "
            "total amount after 3 years. (iii) How long will it take "
            "for the investment to double?" % (a, b))


def gen_stats_short():
    t = ri(0, 3)
    if t == 0:
        vals = ", ".join(str(ri(5, 40)) for _ in range(6))
        return "Calculate the arithmetic mean of " + vals + "."
    if t == 1:
        vals = ", ".join(str(ri(2, 20)) for _ in range(7))
        return "Find the median and mode of " + vals + "."
    if t == 2:
        return ("A coin is tossed %d times. Write down the probability "
                "of getting all heads, showing your working." % ri(2, 6))
    return ("The range of a data set is %d and its minimum value is %d. "
            "Find its maximum value, and explain what the range tells "
            "us about the data." % (ri(10, 40), ri(2, 20)))
