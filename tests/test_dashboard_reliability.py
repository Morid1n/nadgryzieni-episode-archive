import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DashboardReliability(unittest.TestCase):
    def evaluate(self, code):
        harness = r"""
const vm = require('node:vm');
const fs = require('node:fs');
const nodes = new Map();
function element() {
    return {textContent: '', children: [], style: {}, dataset: {}, classList: {add() {}},
        append(...items) {this.children.push(...items);}, appendChild(e) {this.append(e);},
        setAttribute(k,v) {this[k]=v;}, replaceChildren(...items) {this.children=items;}};
}
function get(id) {if (!nodes.has(id)) nodes.set(id, element()); return nodes.get(id);}
const ctx = {document: {querySelector:get, createElement:element}, get, console};
const source = fs.readFileSync('script.js','utf8').split('\napplyTheme(getTheme());')[0];
const test = fs.readFileSync(0,'utf8');
Promise.resolve(vm.runInNewContext(source + '\n' + test, ctx, {timeout:3000}))
  .then(result => console.log(JSON.stringify(result)));
"""
        run = subprocess.run(["node", "-e", harness], cwd=ROOT, input=code,
                             capture_output=True, text=True, timeout=8)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_chart_failure_leaves_the_archive_available(self):
        for chart in ['undefined', 'class Broken {static defaults = {font:{}}; constructor(){throw Error("broken");}}']:
            with self.subTest(chart=chart):
                state = self.evaluate("""
                    chartData = {episodes:[{minutes: 42}]};
                    normalizedEpisodes = normalizeEpisodes(chartData.episodes);
                    globalThis.getComputedStyle = () => ({getPropertyValue: () => ''});
                    get('#episode-chart').getContext = () => ({});
                    get('#chart-tooltip').classList.remove = () => {};
                    get('#chart-hint').textContent = 'Najedź na punkt';
                    get('#archive-result-count').textContent = '1 odcinek';
                    globalThis.Chart = """ + chart + """;
                    try { renderChart(); } catch { get('#chart-hint').textContent='uncaught'; }
                    [get('#chart-hint').textContent, get('#archive-result-count').textContent];
                """)
                self.assertIn('Wykres jest chwilowo niedostępny', state[0])
                self.assertEqual(state[1], '1 odcinek')

    def test_chart_requires_a_usable_context(self):
        for mode in ('null-canvas-context', 'null-chart-context', 'valid'):
            with self.subTest(mode=mode):
                state = self.evaluate("""
                    const mode = """ + json.dumps(mode) + """;
                    chartData = {episodes:[{minutes:42, title:'Test'}]};
                    normalizedEpisodes = normalizeEpisodes(chartData.episodes);
                    globalThis.getComputedStyle = () => ({getPropertyValue: () => ''});
                    get('#chart-tooltip').classList.remove = () => {};
                    const canvas = get('#episode-chart');
                    canvas.getContext = type => type === '2d' && mode !== 'null-canvas-context'
                        ? {canvas} : null;
                    let attempts = 0;
                    globalThis.Chart = class {
                        static defaults = {font:{}};
                        constructor(ctx) {
                            attempts++;
                            this.ctx = mode === 'null-chart-context' ? null : ctx;
                            this.canvas = canvas;
                        }
                    };
                    renderChart();
                    archiveState.query = 'test';
                    [attempts, get('#chart-hint').textContent, !!get('#chart-scroll').hidden,
                        chartInstance === null, getFilteredEpisodes().map(e => e.title)];
                """)
                attempts, hint, hidden, cleared, results = state
                self.assertEqual(attempts, 0 if mode == 'null-canvas-context' else 1)
                self.assertEqual(results, ['Test'])
                self.assertEqual(hidden, mode != 'valid')
                self.assertEqual(cleared, mode != 'valid')
                if mode == 'valid':
                    self.assertIn('Najedź na punkt', hint)
                else:
                    self.assertIn('Wykres jest chwilowo niedostępny', hint)
                    self.assertNotIn('Najedź', hint)

    def test_pinned_chart_is_served_locally(self):
        src = 'assets/vendor/chart.js-4.4.1/chart.umd.js'
        self.assertIn(f'src="{src}"', (ROOT / 'index.html').read_text(encoding='utf-8'))
        self.assertIn('Chart.js v4.4.1', (ROOT / src).read_text(encoding='utf-8')[:256])
        self.assertTrue((ROOT / src).with_name('LICENSE.md').is_file())

    def test_data_failure_never_advertises_ready_or_loading(self):
        for response in ['{ok:false,status:503}', '{ok:true,json:async()=>({episodes:[]})}']:
            with self.subTest(response=response):
                state = self.evaluate("""
                    globalThis.fetch = async () => (""" + response + """);
                    get('#latest-release-title').textContent = 'Ładowanie danych…';
                    get('#chart-hint').textContent = 'Najedź na punkt';
                    loadData().then(()=>[get('#data-status').textContent,
                        get('#latest-release-title').textContent, get('#chart-hint').textContent,
                        get('#load-more').hidden, get('#episode-search').disabled,
                        get('#archive-result-count').textContent]);
                """)
                self.assertEqual(state[0], 'Brak danych')
                self.assertNotIn('Ładowanie', state[1])
                self.assertNotIn('Najedź', state[2])
                self.assertTrue(state[3] and state[4])
                self.assertIn('niedostępne', state[5])

    def test_warsaw_rollover_before_and_after_first_publication(self):
        actual = self.evaluate("""
            normalizedEpisodes = [{date:'2026-12-31', y:40}];
            function inspectYear(iso) {
                renderYearlyStats(new Date(iso));
                return [get('#yearly-axis-end').textContent,
                        get('#yearly-episode-chart')['aria-label'],
                        get('#yearly-caption').textContent,
                        get('#yearly-highlight-count-meta').textContent];
            }
            const before = inspectYear('2026-12-31T22:59:59Z');
            const gap = inspectYear('2026-12-31T23:00:00Z');
            normalizedEpisodes.push({date:'2027-01-03',y:33});
            [before, gap, inspectYear('2027-01-04T00:00:00Z')];
        """)
        before, gap, after = actual
        self.assertEqual(before[0], '2026 YTD')
        self.assertEqual(before[3].count('YTD'), 1)
        self.assertEqual(gap[0], '2026')
        self.assertNotIn('YTD', gap[3])
        self.assertEqual(after[0], '2027 YTD')
        self.assertIn('2026—2027', after[1])
        self.assertIn('2027', after[2])
        self.assertNotIn('2026', (ROOT / 'index.html').read_text(encoding='utf-8'))
