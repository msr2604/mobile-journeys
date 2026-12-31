"""The 50 rules of WCAG 2.1 Level A and AA, in plain words, and how a person checks each.

They are the rules the U.S. ADA Title II rule asks of state and local government apps
(28 CFR 35.200). `by_hand` is what to try on the phone: a tool settles few rules alone.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Criterion:
    id: str                          # "1.4.3"
    name: str
    level: str                       # A or AA
    means: str                       # in plain words
    by_hand: str                     # what a person tries on the phone
    note: str = ""                   # how it reads for an app, where that is not plain


SETS = ("Written for sets of pages. W3C's guidance for software says sets of programs are "
        "extremely rare, so it seldom bears on one app.")
READER = "With TalkBack or VoiceOver on, "

WCAG21_AA = (
    Criterion("1.1.1", "Non-text Content", "A",
              "Pictures and icons have words a screen reader can say.",
              READER + "swipe to each picture and icon. Does it say what it means or does? "
              "Is decoration skipped?"),
    Criterion("1.2.1", "Audio-only and Video-only (Prerecorded)", "A",
              "A recording that is only sound, or only picture, also comes as text.",
              "Play each sound-only or silent recording. Is there a transcript or description?"),
    Criterion("1.2.2", "Captions (Prerecorded)", "A",
              "Recorded videos have captions.",
              "Play each video with the sound off. Do captions give all the speech and sounds?"),
    Criterion("1.2.3", "Audio Description or Media Alternative (Prerecorded)", "A",
              "What a video only shows is also told in sound or text.",
              "Listen to each video without looking. Is anything important missing?"),
    Criterion("1.2.4", "Captions (Live)", "AA",
              "Live video has captions.",
              "If the app streams live video, are there live captions?"),
    Criterion("1.2.5", "Audio Description (Prerecorded)", "AA",
              "Recorded videos have a spoken description of what is only shown.",
              "Is there an audio-described version of each video that needs one?"),
    Criterion("1.3.1", "Info and Relationships", "A",
              "Headings, lists, and the label of a field are told to a screen reader too.",
              READER + "move by headings and through forms. Is each heading called a heading, "
              "and each field read with its label?"),
    Criterion("1.3.2", "Meaningful Sequence", "A",
              "The screen is read out in an order that makes sense.",
              READER + "swipe through each screen from the top. Does the order make sense?"),
    Criterion("1.3.3", "Sensory Characteristics", "A",
              "Instructions do not rely only on shape, colour, size, place or sound.",
              "Read the instructions. Would \"tap the round button on the right\" make sense "
              "without seeing the screen?"),
    Criterion("1.3.4", "Orientation", "AA",
              "The app works both upright and sideways.",
              "Unlock rotation and turn the phone on each screen. Does it turn, with "
              "everything still there?"),
    Criterion("1.3.5", "Identify Input Purpose", "AA",
              "Fields about the user (name, email, address) tell the phone what they are for.",
              "Tap the name, email, phone and address fields. Does the phone offer to fill "
              "them in?"),
    Criterion("1.4.1", "Use of Color", "A",
              "Nothing is told by colour alone.",
              "Turn on greyscale. Can you still tell links, errors, states and chart parts "
              "apart?"),
    Criterion("1.4.2", "Audio Control", "A",
              "Sound that starts by itself for more than 3 seconds can be stopped.",
              "Does any sound start by itself? Can you stop it, or turn it down apart from "
              "the screen reader?"),
    Criterion("1.4.3", "Contrast (Minimum)", "AA",
              "Text stands out from its background: 4.5 to 1, or 3 to 1 for large text "
              "(large text is counted from 18 dp).",
              "Measure the faintest text with a contrast tool, in light and dark mode."),
    Criterion("1.4.4", "Resize Text", "AA",
              "Text can grow to twice its size and nothing is lost.",
              "Set the phone's text size to at least 200%. Is any text cut off, covered or "
              "out of reach?"),
    Criterion("1.4.5", "Images of Text", "AA",
              "Words are real text, not a picture of text.",
              "Change the text size. Words that do not change may be pictures. Logos are fine."),
    Criterion("1.4.10", "Reflow", "AA",
              "Made large, content still fits without scrolling in two directions.",
              "With large text and large display size, can you read each screen by scrolling "
              "one way only? Maps and tables may need two."),
    Criterion("1.4.11", "Non-text Contrast", "AA",
              "Icons, field edges and marks that show a state stand out: 3 to 1.",
              "Measure icons, field outlines, switches and selected marks with a contrast "
              "tool."),
    Criterion("1.4.12", "Text Spacing", "AA",
              "Nothing breaks when a user widens the space between lines and letters.",
              "For web pages inside the app, widen the text spacing. Is anything cut off?",
              "It covers text written in a markup language: mostly web pages shown inside "
              "an app."),
    Criterion("1.4.13", "Content on Hover or Focus", "AA",
              "Tips that pop up can be closed, pointed at, and stay until dismissed.",
              "With a mouse or keyboard attached, make each tip appear. Can you close it "
              "without moving away?"),
    Criterion("2.1.1", "Keyboard", "A",
              "Everything can be done with a keyboard.",
              "Attach a keyboard (on iPhone, turn on Full Keyboard Access) and do each main "
              "task without touching the screen."),
    Criterion("2.1.2", "No Keyboard Trap", "A",
              "A keyboard user can always move on.",
              "With a keyboard, move into and out of every field, web page, map and player."),
    Criterion("2.1.4", "Character Key Shortcuts", "A",
              "Single-key shortcuts can be turned off or changed.",
              "With a keyboard, press single letters outside text fields. Does anything "
              "happen that you cannot turn off?"),
    Criterion("2.2.1", "Timing Adjustable", "A",
              "People get enough time, or can ask for more.",
              "Look for time limits, sign-outs and messages that vanish. Can you extend them?"),
    Criterion("2.2.2", "Pause, Stop, Hide", "A",
              "What moves or updates by itself can be paused.",
              "Does anything move, scroll or update by itself for more than 5 seconds? Can "
              "you stop it?"),
    Criterion("2.3.1", "Three Flashes or Below Threshold", "A",
              "Nothing flashes more than three times a second.",
              "Watch videos and animations. If anything flashes fast, test it with a flash "
              "tool."),
    Criterion("2.4.1", "Bypass Blocks", "A",
              "Repeated content can be skipped.",
              READER + "can you jump to the main content by headings?", SETS),
    Criterion("2.4.2", "Page Titled", "A",
              "It is clear what you are looking at.",
              READER + "open each screen. Is its name, or the app's, clear?",
              "W3C's guidance for software asks for a name on the program; naming each "
              "screen is good practice."),
    Criterion("2.4.3", "Focus Order", "A",
              "Focus moves in an order that makes sense.",
              "With a keyboard and with a screen reader, open and close menus and dialogs. "
              "Does focus go in, and come back?"),
    Criterion("2.4.4", "Link Purpose (In Context)", "A",
              "It is clear where each link goes.",
              READER + "listen to each link and the text around it. Is it clear where it goes?"),
    Criterion("2.4.5", "Multiple Ways", "AA",
              "There is more than one way to find a page.",
              "Can you reach content by menu and by search?", SETS),
    Criterion("2.4.6", "Headings and Labels", "AA",
              "Headings and labels say what a thing is or does.",
              "Read each heading, button and field label by itself. Is it clear?"),
    Criterion("2.4.7", "Focus Visible", "AA",
              "A keyboard user can see where they are.",
              "With a keyboard, move through each screen. Can you always see what is focused?"),
    Criterion("2.5.1", "Pointer Gestures", "A",
              "Nothing needs two fingers or a drawn path with no simpler way.",
              "Find every swipe, pinch and drag. Is there a button that does the same?"),
    Criterion("2.5.2", "Pointer Cancellation", "A",
              "A slip of the finger can be taken back.",
              "Press a button, slide off, and lift. Nothing should happen."),
    Criterion("2.5.3", "Label in Name", "A",
              "The words on a control are in the name read out for it.",
              "With Voice Access or Voice Control, say \"tap\" and the words you see. Does "
              "it work?"),
    Criterion("2.5.4", "Motion Actuation", "A",
              "Shaking or tilting is never the only way.",
              "Does shaking or tilting do anything? Is there a button for it, and can it be "
              "turned off?"),
    Criterion("3.1.1", "Language of Page", "A",
              "The screen reader knows which language to speak.",
              READER + "check that text is spoken in the right language."),
    Criterion("3.1.2", "Language of Parts", "AA",
              "Passages in another language are spoken in that language.",
              READER + "find text in another language. Is it spoken correctly?"),
    Criterion("3.2.1", "On Focus", "A",
              "Nothing surprising happens just by moving to a control.",
              "With a keyboard, move to each control without pressing it. Does anything open?"),
    Criterion("3.2.2", "On Input", "A",
              "Changing a setting or field does not move you without warning.",
              "Change each switch, menu and field. Are you taken somewhere without warning?"),
    Criterion("3.2.3", "Consistent Navigation", "AA",
              "Menus stay in the same order.",
              "Do tabs and menus keep their order across screens?", SETS),
    Criterion("3.2.4", "Consistent Identification", "AA",
              "The same thing has the same name everywhere.",
              "Does the same icon or action have the same name on every screen?", SETS),
    Criterion("3.3.1", "Error Identification", "A",
              "Mistakes are pointed out in text.",
              "Leave required fields empty and type wrong values. Does text say which field "
              "is wrong, and why?"),
    Criterion("3.3.2", "Labels or Instructions", "A",
              "Fields say what to type.",
              "Before typing, is it clear what each field wants, and in what form?"),
    Criterion("3.3.3", "Error Suggestion", "AA",
              "An error says how to put it right.",
              "Make mistakes in each form. Does the message say how to fix them?"),
    Criterion("3.3.4", "Error Prevention (Legal, Financial, Data)", "AA",
              "Payments, legal steps and deletions can be checked, corrected or undone.",
              "Before paying, submitting or deleting, can you review it, or undo it after?"),
    Criterion("4.1.1", "Parsing", "A",
              "The code behind the page is well formed.",
              "For web pages inside the app, run an HTML checker.",
              "About markup, so mostly web pages shown inside an app. W3C removed it from "
              "WCAG 2.2; the U.S. rule still names 2.1, which has it."),
    Criterion("4.1.2", "Name, Role, Value", "A",
              "A screen reader can tell what each control is, its name and its state.",
              READER + "swipe to every control. Do you hear its name, that it is a button or "
              "switch, and whether it is on?"),
    Criterion("4.1.3", "Status Messages", "AA",
              "Short messages (saved, 3 results, error) are read out by themselves.",
              READER + "save, search and make an error. Is the message spoken without you "
              "looking for it?"),
)
