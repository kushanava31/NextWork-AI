import next from "@next/eslint-plugin-next";
import tseslint from "typescript-eslint";
export default [
  { ignores: [".next/**", "next-env.d.ts", "lib/api.generated.ts", "test-results/**", "playwright-report/**"] },
  ...tseslint.configs.recommended,
  { files: ["**/*.ts","**/*.tsx"], plugins: { "@next/next": next }, rules: {
    ...next.configs.recommended.rules, "@next/next/no-html-link-for-pages": ["error", "./app"]
  } },
];
