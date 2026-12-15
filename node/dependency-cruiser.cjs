// Company default for dependency-cruiser: no circular imports. A repo that has its own
// .dependency-cruiser.cjs (for example with layer rules) is checked with that file instead.
module.exports = {
  forbidden: [
    {
      name: 'no-circular',
      severity: 'error',
      comment: 'Circular imports make modules impossible to understand or test on their own.',
      from: {},
      to: { circular: true },
    },
  ],
  options: {
    doNotFollow: { path: 'node_modules' },
    exclude: { path: '(^|/)(node_modules|dist|build|\\.qg)/' },
    tsPreCompilationDeps: true,
  },
};
