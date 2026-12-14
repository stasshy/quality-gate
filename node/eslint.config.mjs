// ESLint flat config used by the quality gate. Thresholds come from quality-gate.yml
// through the QG_ESLINT_OPTIONS environment variable (set by run_ts.py).
import js from '@eslint/js';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import jsxA11y from 'eslint-plugin-jsx-a11y';
import sonarjs from 'eslint-plugin-sonarjs';
import globals from 'globals';

const opts = JSON.parse(process.env.QG_ESLINT_OPTIONS || '{}');
const complexity = opts.complexity ?? 10;
const params = opts.params ?? 5;
const depth = opts.depth ?? 4;
const denylist = opts.denylist ?? ['data', 'data1', 'data2', 'temp', 'tmp', 'foo', 'bar', 'obj'];

export default [
  {
    ignores: ['**/node_modules/**', '**/dist/**', '**/build/**', '**/qg-build/**', '**/*.d.ts'],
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
      // Size
      complexity: ['warn', { max: complexity }],
      'sonarjs/cognitive-complexity': ['warn', complexity],
      'max-params': ['warn', { max: params }],
      'max-depth': ['warn', { max: depth }],
      // Naming
      '@typescript-eslint/naming-convention': [
        'warn',
        { selector: 'default', format: ['camelCase'], leadingUnderscore: 'allow' },
        { selector: 'variable', format: ['camelCase', 'UPPER_CASE', 'PascalCase'] },
        { selector: 'function', format: ['camelCase', 'PascalCase'] },
        { selector: 'typeLike', format: ['PascalCase'] },
        { selector: 'enumMember', format: ['PascalCase', 'UPPER_CASE'] },
        { selector: ['objectLiteralProperty', 'typeProperty', 'import'], format: null },
      ],
      'id-denylist': ['warn', ...denylist],
      // Leftovers
      'no-console': 'warn',
      'no-warning-comments': ['warn', { terms: ['todo', 'fixme'], location: 'start' }],
      '@typescript-eslint/no-magic-numbers': [
        'warn',
        { ignore: [-1, 0, 1, 2], ignoreArrayIndexes: true, ignoreDefaultValues: true, ignoreEnums: true },
      ],
      'sonarjs/no-commented-code': 'warn',
      '@typescript-eslint/no-unused-vars': 'warn',
      // Errors
      'no-empty': ['warn', { allowEmptyCatch: false }],
      // Types
      '@typescript-eslint/no-explicit-any': 'warn',
      // React
      'react-hooks/rules-of-hooks': 'warn',
      'react-hooks/exhaustive-deps': 'warn',
      ...Object.fromEntries(
        Object.keys(jsxA11y.flatConfigs.recommended.rules).map((rule) => [rule, 'warn']),
      ),
    },
  },
];
