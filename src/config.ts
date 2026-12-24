/** Everything you are likely to rename once the problem statement is out. */
export const config = {
  name: "Hotplate",
  headline: "Everything on the stove, in one place.",
  pitch:
    "Track what's cooking, see what needs attention, and ask the assistant what to do next.",

  /** The main thing people manage in the app. */
  item: { one: "recipe", many: "recipes" },
  categories: ["Breakfast", "Lunch", "Dinner", "Snack"],

  steps: [
    { title: "Add a recipe", text: "Give it a name, a category and a few notes." },
    { title: "Keep it moving", text: "Mark it ready, cooking or done as you go." },
    { title: "Ask for help", text: "The assistant suggests what to do next." },
  ],

  features: [
    { title: "See the whole kitchen", text: "The dashboard shows what's active, what's finished and how busy the week has been." },
    { title: "Find anything fast", text: "Search by name and filter by status without leaving the page." },
    { title: "Talk it through", text: "Ask a question in plain words and get an answer in the same place." },
  ],

  nav: [
    { to: "/app", label: "Dashboard" },
    { to: "/app/items", label: "Recipes" },
    { to: "/app/assistant", label: "Assistant" },
    { to: "/app/settings", label: "Settings" },
  ],

  assistantPrompts: ["What should I cook next?", "What's still cooking?", "Plan a quick dinner"],
};

export const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
