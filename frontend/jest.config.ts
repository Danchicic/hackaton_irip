import type { Config } from "jest";
import nextJest from "next/jest.js";

const createJestConfig = nextJest({ dir: "./" });

const config: Config = {
  coverageProvider: "v8",
  testEnvironment: "jsdom",
  setupFilesAfterEnv: ["<rootDir>/jest.setup.ts"],
  moduleNameMapper: {
    "^@/(.*)$": "<rootDir>/src/$1",
    // ESM-сборка axios не трансформируется Jest: берём CommonJS-сборку для браузера
    "^axios$": "<rootDir>/node_modules/axios/dist/browser/axios.cjs",
  },
  testMatch: ["<rootDir>/src/**/*.test.{ts,tsx}"],
  clearMocks: true,
  restoreMocks: true,
};

export default createJestConfig(config);
