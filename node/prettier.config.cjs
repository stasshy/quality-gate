// Company Prettier settings, read from gate.yml's company-policy environment variables.
module.exports = {
  printWidth: Number(process.env.LINE_LENGTH || 100),
  tabWidth: Number(process.env.INDENT_WIDTH || 2),
  singleQuote: (process.env.QUOTE_STYLE || 'single') === 'single',
};
