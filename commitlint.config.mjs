export default {
  extends: ['@commitlint/config-conventional'],
  // allow capitals/acronyms in subjects (e.g. "LLMS", "PWA")
  rules: { 'subject-case': [0] },
}
