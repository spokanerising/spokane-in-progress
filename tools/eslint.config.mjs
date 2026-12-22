// One check for the site's JavaScript (issue #79): no misspelled or undefined
// names. Run by tools/lint.sh. The scripts share a few names across files
// (Share from share.js, Gloss from glossary.js, Theme from theme.js, Toc from toc.js, SIPSuggest from suggest.js, MyList from mylist.js), listed here.
import globals from "globals";

export default [
  {
    files: ["*.js"],
    ignores: ["sw.js"],
    languageOptions: {
      ecmaVersion: 2023,
      sourceType: "script",
      globals: { ...globals.browser, maplibregl: "readonly", Share: "readonly", Gloss: "readonly", Theme: "readonly", Stages: "readonly", Toc: "readonly", SIPSuggest: "readonly", MyList: "readonly" },
    },
    rules: { "no-undef": "error" },
  },
  {
    files: ["sw.js"],
    languageOptions: { ecmaVersion: 2023, sourceType: "script", globals: globals.serviceworker },
    rules: { "no-undef": "error" },
  },
  {
    files: ["functions/**/*.js"],
    languageOptions: { ecmaVersion: 2023, sourceType: "module", globals: { ...globals.serviceworker, AbortSignal: "readonly" } },
    rules: { "no-undef": "error" },
  },
];
