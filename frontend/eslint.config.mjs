import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

/** Слои FSD снизу вверх. Импорт разрешён только из слоёв ниже (и из своего слайса). */
const fsdBoundaries = [
  {
    files: ["src/shared/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        { patterns: [{ group: ["@/entities/*", "@/features/*", "@/_pages/*", "@/_app/*", "@/widgets/*"], message: "shared не импортирует верхние слои FSD" }] },
      ],
    },
  },
  {
    files: ["src/entities/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        { patterns: [{ group: ["@/features/*", "@/_pages/*", "@/_app/*", "@/widgets/*"], message: "entities импортирует только shared" }] },
      ],
    },
  },
  {
    files: ["src/features/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        { patterns: [{ group: ["@/_pages/*", "@/_app/*", "@/widgets/*"], message: "features импортирует только entities и shared" }] },
      ],
    },
  },
  {
    files: ["src/_pages/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        { patterns: [{ group: ["@/_app/*"], message: "pages не импортирует app" }] },
      ],
    },
  },
];

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  ...fsdBoundaries,
  globalIgnores([
    ".next/**",
    "out/**",
    "build/**",
    "coverage/**",
    "next-env.d.ts",
    "src/shared/api/schema.d.ts",
  ]),
]);

export default eslintConfig;
