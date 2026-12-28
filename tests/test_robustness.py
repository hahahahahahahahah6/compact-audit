import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from compact_audit.audit import audit
from compact_audit.cli import main
from compact_audit.extract import extract, normalize, read_transcript


class RobustnessTests(unittest.TestCase):
    def read(self, content, suffix):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ('transcript' + suffix)
            path.write_text(content, encoding='utf-8')
            return read_transcript(path)

    def test_paths(self):
        for path in ('/home/hao/project/src/foo.py', '~/workspace/proj/src/foo.py',
                     r'src\foo.py', r'C:\proj\bar.py', 'C:/proj/bar.py',
                     './src/foo.py', '../src/foo.py'):
            with self.subTest(path=path):
                item = extract(['Edited ' + path + '.']).items[0]
                self.assertEqual(item.key, normalize(path))
                self.assertEqual(item.basename, normalize(path.replace('\\', '/').split('/')[-1]))

    def test_extended_paths(self):
        for path in ('config.yml', 'styles.css', 'run.sh', 'index.html', 'main.cpp',
                     'App.tsx', 'Dockerfile', 'Makefile', '.gitignore', '.env.example',
                     'LICENSE', '/project/Dockerfile'):
            with self.subTest(path=path):
                self.assertEqual(extract(['Edited ' + path]).items[0].key, normalize(path))
        self.assertEqual(extract(['Edited https://example.com/foo.py']).items, [])

    def test_jsonl_bom_and_structured_blocks(self):
        records = [
            {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Decision: use redis'}, {'type': 'image', 'source': 'abc'}]},
            {'message': {'role': 'assistant', 'content': 'TODO one'}},
            {'message': {'content': [{'type': 'text', 'text': 'TODO two'}]}},
            {'content': [{'type': 'tool_result', 'content': [{'type': 'text', 'text': 'TODO three'}]}]},
            {'content': 7},
        ]
        lines, errors = self.read('\ufeff' + '\n'.join(json.dumps(x) for x in records), '.jsonl')
        self.assertEqual(lines, ['Decision: use redis', 'TODO one', 'TODO two', 'TODO three'])
        self.assertEqual(errors, 1)

    def test_json_documents(self):
        entries = ['TODO one', {'message': {'content': 'TODO two'}}, 7]
        self.assertEqual(self.read(json.dumps(entries), '.json'), (['TODO one', 'TODO two'], 1))
        self.assertEqual(self.read(json.dumps({'messages': entries[:2]}), '.json'), (['TODO one', 'TODO two'], 0))
        self.assertEqual(self.read('{bad', '.json'), ([], 1))
        self.assertEqual(self.read('{}', '.json'), ([], 1))

    def test_boundaries_and_unicode(self):
        self.assertEqual(audit(extract(['Edited src/migrate.py']), 'notmigrate.py')['kept'], 0)
        self.assertEqual(audit(extract(['Decision: use redis']), 'decision use redish hue')['kept'], 0)
        self.assertEqual(audit(extract(['Decision: café migration']), 'Decision: cafe\u0301 migration')['kept'], 1)

    def test_truncation(self):
        lines = ['TODO task {}'.format(i) for i in range(501)]
        extraction = extract(lines)
        self.assertEqual(audit(extraction, '\n'.join(lines))['exit_code'], 1)
        extraction.parse_errors = 1
        self.assertEqual(audit(extraction, '\n'.join(lines))['exit_code'], 2)

    def test_stdin_and_bom_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            transcript = root / 'transcript.txt'
            summary = root / 'summary.md'
            transcript.write_text('Decision: use redis', encoding='utf-8')
            summary.write_text('\ufeffDecision: use redis', encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['audit', '-', str(summary)], stdin=io.StringIO('{"content":"Decision: use redis"}\n')), 0)
                self.assertEqual(main(['audit', '-', str(summary)], stdin=io.StringIO('Decision: use redis')), 0)
                self.assertEqual(main(['audit', str(transcript), '-'], stdin=io.StringIO('Decision: use redis')), 0)
            with contextlib.redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit) as caught:
                main(['audit', '-', '-'], stdin=io.StringIO(''))
            self.assertEqual(caught.exception.code, 2)
            self.assertIn('cannot both be stdin', error.getvalue())
