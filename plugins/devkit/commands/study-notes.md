---
description: Turn a syllabus and past paper PDFs into exam-oriented notes
argument-hint: "<syllabus PDF> [past paper PDF] [marks]"
disable-model-invocation: true
---

Create exam notes from: `$ARGUMENTS`. The first PDF is the syllabus, an optional second PDF is a past paper, and an optional number is the exam's total marks (if none is given, use 50).

1. Read the PDFs with the Read tool. For long ones, read in chunks using `pages`.
2. List the syllabus units. If a past paper is given, map each question to a unit and weight units by how often and how heavily they appear.
3. Write notes per unit, highest-weighted first. For each unit include definitions, diagrams described in text, and likely questions with model answers sized to the marks (about 1 page per 10 marks; a 2-mark answer is 2-3 lines).
4. Infer the subject from the syllabus title, in kebab-case, and write `notes-<subject>.md` in the current directory.
5. Report the file path and the unit weighting.
