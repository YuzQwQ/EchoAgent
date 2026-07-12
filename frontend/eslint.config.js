const eslint = require('@eslint/js');
const tseslint = require('typescript-eslint');
const vue = require('eslint-plugin-vue');
const vueParser = require('vue-eslint-parser');

module.exports = [
  { ignores: ['renderer/**', 'dist*/**', 'node_modules/**'] },
  eslint.configs.recommended,
  ...tseslint.configs.recommended,
  ...vue.configs['flat/recommended'],
  {
    files: ['src/**/*.vue'],
    languageOptions: {
      parser: vueParser,
      parserOptions: { parser: tseslint.parser, extraFileExtensions: ['.vue'], sourceType: 'module' },
    },
  },
  {
    files: ['src/**/*.{ts,vue}'],
    languageOptions: { globals: { window: 'readonly', document: 'readonly', navigator: 'readonly', performance: 'readonly', CustomEvent: 'readonly', Event: 'readonly', FileReader: 'readonly', Audio: 'readonly', WebSocket: 'readonly', URL: 'readonly', HeadersInit: 'readonly', MediaStream: 'readonly', HTMLElement: 'readonly', HTMLAudioElement: 'readonly', HTMLCanvasElement: 'readonly', HTMLDivElement: 'readonly', HTMLTextAreaElement: 'readonly', HTMLInputElement: 'readonly', MouseEvent: 'readonly', PointerEvent: 'readonly', KeyboardEvent: 'readonly' } },
    rules: {
      '@typescript-eslint/no-explicit-any': 'off',
      'vue/multi-word-component-names': 'off',
      'vue/html-self-closing': 'off',
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off',
      'vue/html-closing-bracket-newline': 'off',
      'vue/html-indent': 'off',
    },
  },
];
