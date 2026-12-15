// Company Prettier settings, read from the company-policy environment variables (configs/policy.env).
module.exports = {
  printWidth: Number(process.env.LINE_LENGTH || 100),
  tabWidth: Number(process.env.INDENT_WIDTH || 2),
  singleQuote: (process.env.QUOTE_STYLE || 'single') === 'single',
};
