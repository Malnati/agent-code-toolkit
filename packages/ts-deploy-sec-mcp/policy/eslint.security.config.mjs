import security from "eslint-plugin-security";
import parser from "@typescript-eslint/parser";
import react from "eslint-plugin-react";

const release = {
  rules: {
    "no-scan-suppression": {
      meta: {type: "problem", schema: [], messages: {suppression: "Release checks cannot be suppressed inline."}},
      create(context) {
        return {
          Program() {
            for (const comment of context.sourceCode.getAllComments()) {
              if (/\b(?:oxlint|eslint)-(?:disable|ignore)\b|@ts-(?:nocheck|ignore|expect-error)\b/.test(comment.value)) {
                context.report({loc: comment.loc, messageId: "suppression"});
              }
            }
          },
        };
      },
    },
  },
};

export default [{
  files: ["**/*.{js,cjs,mjs,jsx,ts,cts,mts,tsx}"],
  languageOptions: {parser, parserOptions: {ecmaFeatures: {jsx: true}}},
  plugins: {security, react, release},
  rules: {
    ...security.configs.recommended.rules,
    "react/no-danger": "error",
    "release/no-scan-suppression": "error",
    "no-restricted-properties": ["error", {property: "innerHTML"}, {property: "outerHTML"},
      {property: "insertAdjacentHTML"}],
  },
}];
