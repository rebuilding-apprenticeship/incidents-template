# INC-08 · Shadow notes (company mode)

**AI policy: OFF** · ~1 hour per note, at least three over the programme · Competencies: C2 reading, C6 communication, C1 mental models

## Why no tools here

The note is a record of what *you* saw and didn't understand. A model can summarise an incident; it can't tell you what surprised you, and the surprise is the learning.

Nobody checks whether you used AI. If you do, the only person who loses is you.

## Brief

> When you shadow a real incident or attend a real postmortem, write a shadow note within 2 working days (≤300 words): what happened as you understood it, what surprised you, one thing the responders did that you'd copy, one question you'd ask the IC or author.

This exercise is for company-sponsored cohorts only. Real incidents carry things a game day can't: real stakes, real fatigue, organisational friction, and the gap between how a system is documented and how it behaves.

The rules for shadowing:

| Rule | Detail |
|---|---|
| Access | **Read-only.** You're added to the incident channel and can view dashboards and logs. You have no production write access and no paging duties for company services (outside your own `OWN` Mode B service) |
| Participation | Stay silent during the incident unless the IC invites a question. Private questions go to your "shadow buddy": any senior who isn't actively responding |
| Frequency | Shadow at least 3 real incidents over the programme. If real incidents are rare, replays count |
| Postmortems | Attend at least 3 real postmortem meetings and write a note for each |
| Replays | Where live shadowing is impractical, the company shares redacted postmortems and timelines; you do INC-05 on them, and may write a shadow note with Kind: replay |
| Confidentiality | Shadow notes stay in the company's systems, visible to you and your mentor. They never go in your exportable portfolio unless the company redacts and approves them |
| Opt-out | The company may exempt incidents involving security, customer data breaches or personnel |

**Where to keep this folder.** Because of the confidentiality rule, keep `INC-08/` only in the copy of this repository that your company hosts, or wherever your mentor tells you to. Don't push shadow notes to a personal repository. If you're unsure whether something may be written down, leave it out and ask your mentor.

## Material

`course/templates/shadow-note.md`. `python run.py start INC-08 --name <short-name>` creates `INC-08/<short-name>.md`. Run it again for each note. Pick names that don't reveal customers or systems.

## Deliverables

- `INC-08/<short-name>.md`: one note per incident, postmortem meeting or replay, at least three over the programme

## What the checks verify

Run `python run.py check INC-08`. For every note present:

1. the header has a Kind (incident, postmortem meeting or replay), the date of the incident or meeting, and the date you wrote it (not before the incident);
2. the four parts are filled in your words, and the question part asks a question;
3. at most 300 words in those parts.

At least one note is required. The output reports, without passing or failing, how many you have against the minimum of three, and any note written more than 2 working days after its incident or meeting.

## What they can't judge

Content: whether you understood what happened, and whether your question is a good one. Your mentor reads each note and, where possible, arranges for you to ask your question to the actual IC or author.

## Submitting

`python run.py submit INC-08` after each note (to your company-hosted repository), then mark INC-08 submitted on the website.
