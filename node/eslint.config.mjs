// Company ESLint config (TypeScript/React). Rule severity is the gate's severity:
//   'error' -> Block finding (fails the PR when enforce is on), 'warn' -> comment only.
// Per-repo limits come from environment variables that gate.yml sets from the workflow inputs.
import js from '@eslint/js';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import jsxA11y from 'eslint-plugin-jsx-a11y';
import sonarjs from 'eslint-plugin-sonarjs';
import globals from 'globals';

const env = process.env;
const num = (name, fallback) => Number(env[name] ?? fallback);
const size = env.SIZE_SEVERITY === 'error' ? 'error' : 'warn';   // size limits warn unless a repo says otherwise

export default [
  {
    ignores: ['**/node_modules/**', '**/dist/**', '**/build/**', '**/qg-build/**', '**/.qg/**', '**/*.d.ts'],
  },
  {
    files: ['**/*.{ts,tsx,js,jsx,mjs,cjs}'],
    languageOptions: {
      parser: tseslint.parser,
      ecmaVersion: 'latest',
      sourceType: 'module',
      parserOptions: { ecmaFeatures: { jsx: true } },
      globals: { ...globals.browser, ...globals.node },
    },
    linterOptions: { reportUnusedDisableDirectives: 'off' },
    plugins: {
      '@typescript-eslint': tseslint.plugin,
      'react-hooks': reactHooks,
      'jsx-a11y': jsxA11y,
      sonarjs,
    },
    rules: {
      ...js.configs.recommended.rules,
      'no-undef': 'off',                       // TypeScript checks this
      'no-unused-vars': 'off',                 // replaced by the TypeScript version below
      // Size (per-repo limits)
      complexity: [size, { max: num('MAX_COMPLEXITY', 10) }],
      'sonarjs/cognitive-complexity': [size, num('MAX_COMPLEXITY', 10)],
      'max-params': [size, { max: num('MAX_PARAMS', 5) }],
      'max-depth': [size, { max: num('MAX_NESTING', 4) }],
      'max-statements': [size, { max: num('MAX_STATEMENTS', 50) }],
      // Naming (company policy, blocks)
      '@typescript-eslint/naming-convention': [
        'error',
        { selector: 'default', format: ['camelCase'], leadingUnderscore: 'allow' },
        { selector: 'variable', format: ['camelCase', 'UPPER_CASE', 'PascalCase'] },
        { selector: 'function', format: ['camelCase', 'PascalCase'] },
        { selector: 'typeLike', format: ['PascalCase'] },
        { selector: 'enumMember', format: ['PascalCase', 'UPPER_CASE'] },
        { selector: ['objectLiteralProperty', 'typeProperty', 'import'], format: null },
      ],
      'id-denylist': ['warn', 'data', 'data1', 'data2', 'temp', 'tmp', 'foo', 'bar', 'baz', 'obj', 'stuff', 'thing'],
      // Leftovers (warn)
      'no-console': 'warn',
      'no-warning-comments': ['warn', { terms: ['todo', 'fixme'], location: 'start' }],
      '@typescript-eslint/no-magic-numbers': [
        'warn',
        { ignore: [-1, 0, 1, 2], ignoreArrayIndexes: true, ignoreDefaultValues: true, ignoreEnums: true },
      ],
      'sonarjs/no-commented-code': 'warn',
      '@typescript-eslint/no-unused-vars': 'warn',
      // Errors
      'no-empty': ['error', { allowEmptyCatch: false }],
      '@typescript-eslint/no-explicit-any': 'warn',
      // React
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'warn',
      ...Object.fromEntries(
        Object.keys(jsxA11y.flatConfigs.recommended.rules).map((rule) => [rule, 'warn']),
      ),
    },
  },
];
