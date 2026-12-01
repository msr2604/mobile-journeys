# Example: Wikipedia for Android

What one full run of journey gives for a real app, without running anything yourself. The
app is [Wikipedia for Android](https://github.com/wikimedia/apps-android-wikipedia)
(version `50619-r-2026-11-18`), walked signed out on an Android emulator in November 2026
with `claude-opus-5-5`. Every number here comes from journey's own records of that run.

These are machine findings from one run of one build, kept to show what journey's output
looks like. They are not an audit of Wikipedia and not a claim about its current version.

## 1. The journeys

Research read public information about the app and listed 51 journeys; the walk found 13 more in the app itself. Of the 64:

| How it ended | Journeys |
|---|---|
| completed | 42 |
| not finished (another app took over, the phone lacks something, a condition does not hold) | 9 |
| stopped at a safety limit (would publish, costs money, the guard refused) | 5 |
| out of scope (needs an account) | 8 |

A few of them, with how each ended:

| Journey | Result |
|---|---|
| Search for an article and read it | completed, 10 screenshots |
| Organise saved articles into reading lists | completed, 10 screenshots |
| Explore nearby places on the map | completed, 9 screenshots |
| Edit an article | stopped at a safety limit: the next step was Publish |
| Donate to Wikipedia | stopped at a safety limit: it starts a payment |
| Share an article or reading list | not finished: the system share sheet took over |
| Log in or create a Wikipedia account | out of scope: journey never signs in |

Checked against an answer key one person wrote: 53 of 53 listed journeys are real, none of
the 53 real ones was missed, and the second look agreed with the person on 39 of 39. One
rater, so read these as a sanity check, not a benchmark ([How it works](HOW_IT_WORKS.md)).

## 2. Coverage

The source stage counted 113 screens and 244 paths between them that a signed-out user
can reach (31 more screens need sign-in; 4 are behind a safety limit). Across all walks of
the app, journey saw 71 of the 113 screens (63%) and 90 of the 244 paths (37%). How these
are counted, and what they leave out: [Coverage](COVERAGE.md).

## 3. The accessibility scorecard

Eight modules judged the walks: reader, by-ear, colours, keys, layout, localization,
motion and words. `journey scorecard wikipedia` lays their findings against WCAG 2.2:

| WCAG 2.2 | Level | In plain words | Result | Findings | Journeys |
|---|---|---|---|---|---|
| 1.1.1 Non-text Content | A | every picture or icon that does something has a name | fails | 215 | 33 |
| 1.3.2 Meaningful Sequence | A | the screen is read out in an order that makes sense | to look at | 198 | 36 |
| 1.4.1 Use of Color | A | nothing is told by colour alone | fails | 271 | 38 |
| 1.4.3 Contrast (Minimum) | AA | text stands out from its background | fails | 88 | 33 |
| 1.4.4 Resize Text | AA | text can grow to 200% and nothing is lost | fails | 279 | 41 |
| 1.4.11 Non-text Contrast | AA | icons, outlines and state marks stand out too | fails | 169 | 42 |
| 2.1.1 Keyboard | A | everything can be done with a keyboard or a switch | to look at | 4 | 4 |
| 2.2.1 Timing Adjustable | A | nothing important disappears before it can be read | no problem found | | |
| 2.2.2 Pause, Stop, Hide | A | what moves by itself can be paused | no problem found | | |
| 2.4.3 Focus Order | A | moving through the screen follows its layout | to look at | 198 | 36 |
| 2.4.6 Headings and Labels | AA | names say what a thing is or does | fails | 233 | 41 |
| 2.5.1 Pointer Gestures | A | no path swipe or multi-finger gesture without another way | no problem found | | |
| 2.5.8 Target Size (Minimum) | AA | controls are big enough to hit | to look at | 14 | 8 |
| 3.2.4 Consistent Identification | AA | the same thing has the same name everywhere | fails | 47 | 31 |
| 3.3.3 Error Suggestion | AA | an error says how to put it right | fails | 2 | 2 |
| 4.1.2 Name, Role, Value | A | a screen reader can tell what every control is | fails | 249 | 36 |

Three findings, as the scorecard shows them:

- **4.32 to 1** for "Add Wikipedia languages" on the search screen (#72777d on #f9fafb),
  where 1.4.3 asks for 4.5 to 1. Measured from the screenshot's pixels, no model.
- **"unlabeled, button"** is all a screen reader says for a button on an article with the
  toolbar tip open (1.1.1).
- **A control that only a long press reaches**, with nothing saying it takes one, while
  looking up a word's definition: a keyboard or a switch cannot do it (2.1.1).

How to read it:

- "fails" means at least one finding breaks the rule; "to look at" means a person should
  judge. No finding never means a rule is met: this is evidence, not a statement of
  conformance, and many WCAG rules need a person and are not covered at all.
- A count is of findings, not of distinct problems: one unnamed button seen on 30 screens
  is 30 findings.
- Some of these findings (129) were judged on an earlier walk of the app than the journey
  list above; `journey build wikipedia` judges the latest walk again.

## Run it yourself

```bash
journey run wikipedia                    # research, source, walk, report
journey build wikipedia --with all       # the modules, including the second passes
journey scorecard wikipedia              # the table above
journey serve                            # all of it, with every screenshot, on the dashboard
```

Setup first: [Getting started](GETTING_STARTED.md).
