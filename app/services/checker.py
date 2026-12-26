
# app/services/checker.py

import re

from bs4 import BeautifulSoup

from app.core.config import (
    CORRECT_MARK,
    NEGATIVE_MARK
)


# ==================================================
# OPTION HELPERS
# ==================================================

def normalize_option(value):
    """Convert A/B/C/D and 1/2/3/4 to common numbers."""

    if not value:
        return None

    value = str(value).strip().upper()

    if value in ("A", "B", "C", "D"):
        return str(ord(value) - ord("A") + 1)

    if value in ("1", "2", "3", "4"):
        return value

    return None


def option_label(value):
    """Convert option number to A/B/C/D."""

    if value is None:
        return None

    return chr(ord("A") + int(value) - 1)


def extract_option_number(text):
    """Extract option label from HTML text."""

    if not text:
        return None

    match = re.match(
        r"^\s*([A-D]|[1-4])\s*[.)]",
        text.strip(),
        re.IGNORECASE
    )

    if match:
        return normalize_option(match.group(1))

    return None


# ==================================================
# QUESTION INFORMATION
# ==================================================

def get_question_id(panel):

    for row in panel.select("table.menu-tbl tr"):

        cells = row.find_all("td", recursive=False)

        if len(cells) < 2:
            continue

        label = cells[0].get_text(" ", strip=True).lower()

        if "question id" in label:
            return cells[1].get_text(" ", strip=True)

    return None


def get_question_text(panel):

    table = panel.select_one("table.questionRowTbl")

    if not table:
        return ""

    rows = table.select("tr")

    for row in rows:

        cells = row.find_all("td", recursive=False)

        if len(cells) < 2:
            continue

        first_text = cells[0].get_text(" ", strip=True)

        if re.match(r"Q\.\s*\d+", first_text, re.IGNORECASE):

            question_cell = cells[1]

            # Preserve mathematical image descriptions.
            for img in question_cell.select("img"):
                alt = img.get("alt", "")
                if alt:
                    img.replace_with(f" {alt} ")

            return question_cell.get_text(" ", strip=True)

    return ""


def get_options(panel):

    table = panel.select_one("table.questionRowTbl")

    if not table:
        return []

    options = []

    for cell in table.select("td"):

        option = extract_option_number(
            cell.get_text(" ", strip=True)
        )

        if option is None:
            continue

        text = cell.get_text(" ", strip=True)

        options.append({
            "option": option_label(option),
            "option_number": int(option),
            "text": text
        })

    # Remove duplicate option entries.
    unique = {}

    for item in options:
        unique[item["option_number"]] = item

    return list(unique.values())


def get_option_ids(panel):

    result = {}

    for cell in panel.select("table.menu-tbl td"):

        label = cell.get_text(" ", strip=True).lower()

        match = re.search(
            r"option\s*([1-4])\s*id",
            label
        )

        if match:

            number = match.group(1)

            value = cell.find_next_sibling("td")

            if value:

                result[option_label(number)] = (
                    value.get_text(" ", strip=True)
                )

    return result


# ==================================================
# CHOSEN OPTION
# ==================================================

def chosen_option(panel):

    for cell in panel.select("table.menu-tbl td"):

        label = cell.get_text(" ", strip=True).lower()

        if "chosen option" not in label:
            continue

        next_cell = cell.find_next_sibling("td")

        if not next_cell:
            continue

        value = next_cell.get_text(" ", strip=True)

        if value in ("--", "-", ""):
            return None

        return normalize_option(value)

    return None


# ==================================================
# CORRECT ANSWER DETECTION
# ==================================================

def is_correct_marker(cell):

    # Direct Digialm class is the most reliable indicator.
    classes = [
        str(cls).lower()
        for cls in cell.get("class", [])
    ]

    if "rightans" in classes:
        return True

    if "wrngans" in classes:
        return False

    # Check nested markers.
    for element in cell.find_all(True):

        element_classes = [
            str(cls).lower()
            for cls in element.get("class", [])
        ]

        if "rightans" in element_classes:
            return True

        if "wrngans" in element_classes:
            return False

        if element.name == "img":

            src = element.get("src", "").lower()

            filename = src.rsplit("/", 1)[-1]

            if filename == "tick.png":
                return True

            if filename == "cross.png":
                return False

    # Fallback for green text.
    style = re.sub(
        r"\s+",
        "",
        cell.get("style", "").lower()
    )

    green_colors = (
        "color:green",
        "color:#008000",
        "color:rgb(0,128,0)"
    )

    if any(color in style for color in green_colors):
        return True

    return False


def correct_option(panel):

    table = panel.select_one("table.questionRowTbl")

    if not table:
        return None

    detected = set()

    for cell in table.select("td"):

        option = extract_option_number(
            cell.get_text(" ", strip=True)
        )

        if option is None:
            continue

        if is_correct_marker(cell):
            detected.add(option)

    # Avoid ambiguous answers.
    if len(detected) == 1:
        return detected.pop()

    return None


# ==================================================
# QUESTION EVALUATION
# ==================================================

def evaluate_question(panel, section_name):

    chosen = chosen_option(panel)
    correct = correct_option(panel)

    result = "Unknown"
    marks = 0.0

    if correct is not None:

        if chosen is None:

            result = "Skipped"

        elif chosen == correct:

            result = "Correct"
            marks = CORRECT_MARK

        else:

            result = "Wrong"
            marks = -NEGATIVE_MARK

    return {

        "question_id": get_question_id(panel),

        "section": section_name,

        "question": get_question_text(panel),

        "options": get_options(panel),

        "option_ids": get_option_ids(panel),

        "your_answer": option_label(chosen),

        "correct_answer": option_label(correct),

        "result": result,

        "marks": round(marks, 2)

    }


# ==================================================
# COMPLETE HTML ANALYSIS
# ==================================================

def evaluate_html(html):

    soup = BeautifulSoup(html, "html.parser")

    sections = soup.select("div.section-cntnr")

    if not sections:
        sections = [soup]

    questions = []

    for index, section in enumerate(sections, start=1):

        label = section.select_one("div.section-lbl")

        if label:

            section_name = label.get_text(" ", strip=True)

            section_name = re.sub(
                r"^Section\s*:\s*",
                "",
                section_name,
                flags=re.IGNORECASE
            ).strip()

        else:

            section_name = f"Section {index}"

        if not section_name:
            section_name = f"Section {index}"

        panels = section.select("div.question-pnl")

        for panel in panels:

            questions.append(
                evaluate_question(
                    panel,
                    section_name
                )
            )

    if not questions:
        raise ValueError(
            "No question panels found in the supplied HTML."
        )

    return questions


# ==================================================
# SUMMARY
# ==================================================

def calculate_summary(questions):

    stats = {

        "total_questions": len(questions),

        "attempted": 0,

        "correct": 0,

        "wrong": 0,

        "skipped": 0,

        "unknown": 0,

        "positive_marks": 0.0,

        "negative_marks": 0.0,

        "final_marks": 0.0,

        "accuracy": 0.0

    }

    for question in questions:

        result = question["result"]

        if result == "Correct":

            stats["correct"] += 1
            stats["positive_marks"] += CORRECT_MARK

        elif result == "Wrong":

            stats["wrong"] += 1
            stats["negative_marks"] += NEGATIVE_MARK

        elif result == "Skipped":

            stats["skipped"] += 1

        else:

            stats["unknown"] += 1

    stats["attempted"] = (
        stats["correct"] + stats["wrong"]
    )

    stats["final_marks"] = (
        stats["positive_marks"] - stats["negative_marks"]
    )

    if stats["attempted"]:

        stats["accuracy"] = (
            stats["correct"] / stats["attempted"]
        ) * 100

    for key in (
        "positive_marks",
        "negative_marks",
        "final_marks",
        "accuracy"
    ):

        stats[key] = round(stats[key], 2)

    return stats


# ==================================================
# SECTION SUMMARY
# ==================================================

def section_summary(questions):

    grouped = {}

    for question in questions:

        name = question["section"]

        grouped.setdefault(name, []).append(question)

    return [

        {
            "section_name": name,
            "summary": calculate_summary(items)
        }

        for name, items in grouped.items()

    ]


# ==================================================
# COMPLETE RESULT
# ==================================================

def create_result(questions, source):

    return {

        "source": source,

        "marking_scheme": {

            "correct_mark": CORRECT_MARK,

            "negative_mark": round(NEGATIVE_MARK, 4)

        },

        "summary": calculate_summary(questions),

        "sections": section_summary(questions),

        "questions": questions

    }
