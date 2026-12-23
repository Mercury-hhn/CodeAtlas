export interface CodeToken {
  type: 'plain' | 'kw' | 'tp' | 'fn' | 'str' | 'cm';
  text: string;
}

const KEYWORDS = new Set([
  'public', 'private', 'protected', 'static', 'final', 'class', 'interface', 'enum', 'extends', 'implements',
  'package', 'import', 'return', 'if', 'else', 'for', 'while', 'try', 'catch', 'finally', 'throw', 'throws',
  'new', 'void', 'boolean', 'int', 'long', 'double', 'float', 'this', 'super', 'null', 'true', 'false',
  'def', 'async', 'await', 'from', 'as', 'in', 'not', 'and', 'or', 'elif', 'with', 'pass', 'raise', 'None',
  'True', 'False', 'yield', 'lambda', 'export', 'default', 'const', 'let', 'var', 'function', 'type',
  'typeof', 'instanceof', 'switch', 'case', 'break', 'continue', 'of', 'undefined', 'readonly',
]);

const TOKEN_RE =
  /(\/\/.*$|#.*$|\/\*.*?\*\/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|@\w+|\b[A-Z][A-Za-z0-9_]*\b|\b[a-zA-Z_][A-Za-z0-9_]*\b(?=\s*\()|\b[a-zA-Z_][A-Za-z0-9_]*\b)/g;

export function tokenizeLine(line: string, language: string): CodeToken[] {
  if (!line) return [{ type: 'plain', text: '' }];

  const trimmed = line.trim();
  if (
    (language === 'python' && trimmed.startsWith('#')) ||
    (language !== 'python' && (trimmed.startsWith('//') || trimmed.startsWith('/*') || trimmed.startsWith('*')))
  ) {
    return [{ type: 'cm', text: line }];
  }

  const tokens: CodeToken[] = [];
  let lastIndex = 0;
  TOKEN_RE.lastIndex = 0;

  let m: RegExpExecArray | null;
  while ((m = TOKEN_RE.exec(line)) !== null) {
    if (m.index > lastIndex) {
      tokens.push({ type: 'plain', text: line.slice(lastIndex, m.index) });
    }
    const word = m[0];
    if (word.startsWith('//') || word.startsWith('/*') || (language === 'python' && word.startsWith('#'))) {
      tokens.push({ type: 'cm', text: line.slice(m.index) });
      lastIndex = line.length;
      break;
    } else if (word.startsWith('"') || word.startsWith("'") || word.startsWith('`')) {
      tokens.push({ type: 'str', text: word });
    } else if (word.startsWith('@')) {
      tokens.push({ type: 'tp', text: word });
    } else if (KEYWORDS.has(word)) {
      tokens.push({ type: 'kw', text: word });
    } else if (/^[A-Z]/.test(word)) {
      tokens.push({ type: 'tp', text: word });
    } else if (line[m.index + word.length] === '(') {
      tokens.push({ type: 'fn', text: word });
    } else {
      tokens.push({ type: 'plain', text: word });
    }
    lastIndex = m.index + word.length;
  }

  if (lastIndex < line.length) {
    tokens.push({ type: 'plain', text: line.slice(lastIndex) });
  }
  return tokens;
}
