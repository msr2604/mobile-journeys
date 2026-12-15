// Plain words for what the modules report: each kind of finding as a short sentence anyone
// can follow, and a picture for each group of people a module is for. Only words: a kind
// or a group not listed here is still shown, in the module's own words.

const KINDS = {
  // reading the screen out loud
  unlabeled: "A button has no name, so a screen reader can't say what it does",
  unlabeled_image: "A picture has no description",
  same_label: "Two buttons have the same name, so they sound alike",
  vague_label: "A button's name doesn't say what it does",
  order_jump: "The screen is read out in a jumbled order",
  misled: "What's read out doesn't match what's on screen",
  lost: "The screen reader loses its place",
  tight_target: "A button is a little smaller than a fingertip",
  small_target: "A button is too small to tap easily",
  blind_stuck: "Someone who can't see the screen got stuck",
  // keyboard
  unreachable: "Something you tap can't be reached with a keyboard",
  held: "It needs a long press, which a keyboard can't do",
  gesture: "It needs a swipe or a long press, which a keyboard can't do",
  // colour and contrast
  contrast: "Text is too pale to read easily",
  low_contrast_text: "Text is too pale to read easily",
  low_contrast_part: "An icon or line is too pale to see",
  icon_contrast: "An icon is too pale to see",
  field_contrast: "A text box is hard to see",
  text_over_picture: "Text sits on a picture and is hard to read",
  colour_only: "Something is shown by colour alone",
  states_look_alike: "On and off look almost the same",
  vanishes: "Something disappears in dark mode",
  // bigger text
  clipped: "Text gets cut off when it's made bigger",
  cut_off: "Text gets cut off when it's made bigger",
  overlap: "Words pile on top of each other with bigger text",
  off_screen: "Things slide off the screen with bigger text",
  out_of_reach: "A button can't be reached with bigger text",
  pushed_off: "A button is pushed off the screen with bigger text",
  did_not_grow: "Some text doesn't get bigger",
  // movement and time
  moves: "Something moves by itself",
  vanishing_message: "A message disappears before you can read it",
  // words
  jargon: "Technical words",
  abbreviation: "Short forms that aren't explained",
  long_sentence: "Sentences that are too long",
  two_names: "One thing is called by two names",
  unclear_action: "A button doesn't say what it will do",
  unclear_error: "An error message doesn't say how to fix it",
  unclear_input_error: "A form doesn't say what's wrong with what you typed",
  // other languages
  untranslated: "Words left in English",
  garbled: "Text shows as broken characters",
  mixed: "Two languages mixed on one screen",
  raw_key: "A code name shows instead of words",
  format: "Dates or numbers in the wrong style for the language",
  other: "Other problems",
};

// The module's own name for a kind ("cut_off" -> "cut off") when it has no plain sentence.
export function plainKind(kind) {
  return KINDS[kind] || String(kind || "").replace(/_/g, " ");
}

// A picture and a short name for a group of people, from the words the module uses for
// them. The first match wins, so "low vision or who see colour differently" is colour, not
// big text. A group not listed keeps the module's own words.
const PEOPLE = [
  [/blind/, "🧑‍🦯", "Blind people"],
  [/touch|keyboard/, "⌨️", "Keyboard users"],
  [/colour|color/, "🎨", "Colour-blind and low-vision people"],
  [/low vision/, "🔍", "People who need big text"],
  [/movement|read slowly/, "🌀", "People bothered by movement"],
  [/cognitive|learning|plain/, "📖", "People who need plain words"],
  [/language/, "🌍", "People using another language"],
];
const person = who => PEOPLE.find(([match]) => match.test(String(who || "").toLowerCase()));
export function peopleIcon(who) {
  const p = person(who);
  return p ? p[1] : "👤";
}
export function peopleName(who) {
  const p = person(who);
  return p ? p[2] : capital(who);
}

// "people with low vision" -> "People with low vision"
export function capital(text) {
  const s = String(text || "");
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

// A verdict in plain words, with a mark that is not colour alone.
export const VERDICT = {
  "fails":            {mark: "✕", words: "has problems", tone: "stop"},
  "check":            {mark: "!", words: "worth a look", tone: "warn"},
  "to look at":       {mark: "!", words: "worth a look", tone: "warn"},
  "no problem found": {mark: "✓", words: "fine", tone: "ok"},
  "passes":           {mark: "✓", words: "fine", tone: "ok"},
  "not checked":      {mark: "–", words: "not tested", tone: "idle"},
};
export function plainVerdict(verdict) {
  return VERDICT[verdict] || {mark: "·", words: String(verdict || ""), tone: "idle"};
}
