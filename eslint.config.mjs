// ESLint for the board's JavaScript (web/js), run by scripts/check_js.py and CI (issue #123). The recommended
// rules catch what a reader misses across modules: a name used but never defined or imported (no-undef), a const
// assigned again, a duplicate key, unreachable code. Browser globals are known; the few the board adds itself
// (HQDB from js/hqdb.js, the S/db/ui helpers main.js puts on window for the tests) are listed.
import js from "@eslint/js";
import globals from "globals";

export default [
  { ignores: ["web/vendor/**", "node_modules/**", "tests/golden/**"] },
  js.configs.recommended,
  {
    files: ["web/js/**/*.js"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "module",
      globals: { ...globals.browser, HQDB: "readonly" },
    },
    rules: {
      // An empty catch is how the board says "this may fail and that is fine" (storage off, a voice missing).
      "no-empty": ["error", { allowEmptyCatch: true }],
      // Unused names are reported but do not fail the check: a leftover import is untidy, not a bug.
      "no-unused-vars": ["warn", { args: "none", caughtErrors: "none" }],
    },
  },
];
