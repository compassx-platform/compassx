/**
 * Shared SQL editor with CodeMirror syntax highlighting.
 */

import { useMemo, useRef } from 'react';
import ReactCodeMirror from '@uiw/react-codemirror';
import { sql, StandardSQL } from '@codemirror/lang-sql';
import { syntaxTree } from '@codemirror/language';
import { Prec, RangeSetBuilder } from '@codemirror/state';
import { Decoration, EditorView, ViewPlugin, keymap } from '@codemirror/view';
import './SqlCodeEditor.css';

function tokenClass(name: string) {
  if (name === 'Keyword' || name === 'Bool' || name === 'Null') return 'sql-tok-keyword';
  if (name === 'Type') return 'sql-tok-type';
  if (name === 'Builtin') return 'sql-tok-builtin';
  if (name === 'String' || name === 'Bytes' || name === 'QuotedIdentifier') return 'sql-tok-string';
  if (name === 'Number' || name === 'Bits') return 'sql-tok-number';
  if (name === 'LineComment' || name === 'BlockComment') return 'sql-tok-comment';
  if (name === 'Operator') return 'sql-tok-operator';
  return '';
}

function buildTokenDecorations(view: EditorView) {
  const builder = new RangeSetBuilder<Decoration>();
  const tree = syntaxTree(view.state);
  for (const range of view.visibleRanges) {
    tree.iterate({
      from: range.from,
      to: range.to,
      enter(node) {
        if (node.node.firstChild || node.to <= node.from) return;
        const token = tokenClass(node.name);
        if (token) builder.add(node.from, node.to, Decoration.mark({ class: token }));
      },
    });
  }
  return builder.finish();
}

const tokenHighlighter = ViewPlugin.fromClass(
  class {
    decorations: ReturnType<typeof buildTokenDecorations>;
    constructor(view: EditorView) {
      this.decorations = buildTokenDecorations(view);
    }
    update(update: { docChanged: boolean; viewportChanged: boolean; view: EditorView; startState: EditorView['state'] }) {
      if (update.docChanged || update.viewportChanged || syntaxTree(update.view.state) !== syntaxTree(update.startState)) {
        this.decorations = buildTokenDecorations(update.view);
      }
    }
  },
  { decorations: (value) => value.decorations },
);

interface SqlCodeEditorProps {
  value: string;
  onChange: (value: string) => void;
  onRun?: () => void;
  readOnly?: boolean;
  fontSize?: string;
  showLineNumbers?: boolean;
}

export function SqlCodeEditor({
  value,
  onChange,
  onRun,
  readOnly = false,
  fontSize = '13px',
  showLineNumbers = true,
}: SqlCodeEditorProps) {
  const onRunRef = useRef(onRun);
  onRunRef.current = onRun;

  const extensions = useMemo(() => {
    const runKey = Prec.highest(
      keymap.of([
        {
          key: 'Mod-Enter',
          preventDefault: true,
          run: () => {
            onRunRef.current?.();
            return Boolean(onRunRef.current);
          },
        },
      ]),
    );

    const theme = EditorView.theme({
      '&': {
        height: '100%',
        backgroundColor: 'transparent',
        fontSize,
      },
      '&.cm-focused': {
        outline: 'none',
      },
      '.cm-scroller': {
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Courier New', monospace",
        lineHeight: '1.55',
        overflow: 'auto',
      },
      '.cm-content': {
        padding: '10px 0',
        caretColor: '#111827',
      },
      '.cm-gutters': {
        backgroundColor: 'transparent',
        color: '#9ca3af',
        borderRight: '1px solid #e5e7eb',
      },
      '.cm-activeLine': {
        backgroundColor: 'rgba(15, 23, 42, 0.03)',
      },
      '.cm-activeLineGutter': {
        backgroundColor: 'transparent',
      },
    });

    return [
      sql({ dialect: StandardSQL, upperCaseKeywords: true }),
      tokenHighlighter,
      theme,
      runKey,
      EditorView.lineWrapping,
    ];
  }, [fontSize]);

  return (
    <div className="sql-code-editor">
      <ReactCodeMirror
        value={value}
        height="100%"
        theme="light"
        editable={!readOnly}
        readOnly={readOnly}
        extensions={extensions}
        basicSetup={{
          lineNumbers: showLineNumbers,
          highlightActiveLine: true,
          foldGutter: false,
          syntaxHighlighting: false,
          bracketMatching: true,
          closeBrackets: true,
          autocompletion: false,
        }}
        onChange={onChange}
      />
    </div>
  );
}
