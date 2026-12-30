import json
import unittest
from unittest.mock import Mock
import nadgryzieni_daily as daily


URL = 'https://www.patreon.com/iMagazinePL/posts/623-afterparty-179845197'


def page(**fields):
    post = dict(id='179845197', type='post', campaign={'id': '16406811'},
                postType='podcast', publishedAt='2026-01-03T23:15:00+00:00',
                patreonUrl=URL.removeprefix('https://www.patreon.com'),
                title='623: (Afterparty) Test', audio={'display': {
                    'state': 'ready', 'fullContentDuration': 4522, 'duration': 60}},
                audioPreview={'display': {'duration': 60}})
    post.update(fields)
    data = json.dumps([1, '1:' + json.dumps({'post': post})])
    return '<script>self.__next_f.push(' + data + ')</script>'


class Daily(unittest.TestCase):
    def test_ambiguous_html(self):
        links = daily.Links()
        links.feed(f'<a href="{URL[:-1]}8" href="{URL}">Test</a>')
        self.assertFalse(links.posts)

    def test_ambiguous_identity(self):
        data = json.loads(page().split('push(')[1].split(')</script>')[0])
        data[1] = data[1].replace('"id": "179845197"', '"id": "179845198", "id": "179845197"')
        self.assertIn('179845198', data[1])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            daily.cards('<script>self.__next_f.push(' + json.dumps(data) + ')</script>')

    def test_guid_only(self):
        import nadgryzieni_pipeline as p
        from unittest.mock import patch
        link = 'https://retrorocketnetwork.pl/623-test/'
        main = dict(episode='623', url=link, title='623: Test')
        xml = f'<rss><channel><item><title>623: Test</title><guid>{link}</guid><description><![CDATA[<a href="{URL}">link</a>]]></description></item></channel></rss>'.encode()
        with patch.object(daily, 'listing', return_value=daily.cards(page())) as fetch:
            self.assertEqual(daily.discover(p, xml, [main], []), ([fetch.return_value['179845197']], []))

    def test_public_card(self):
        found = daily.cards(page())
        self.assertIn('179845197', found)
        self.assertEqual(found['179845197']['duration'], '1:15:22')
        self.assertEqual(found['179845197']['date'], '2026-01-04')
        for change in [dict(audio={}), dict(id='12345678'), dict(title='622: (Afterparty) Test'),
                       dict(campaign={'id': '0'}), dict(patreonUrl=URL+'?x'),
                       dict(publishedAt='2099-12-30T12:15:00Z')]:
            self.assertFalse(daily.cards(page(**change)))

    def test_retry_from_archive(self):
        import nadgryzieni_pipeline as p
        from unittest.mock import patch
        link = 'https://retrorocketnetwork.pl/623-test/'
        main = dict(episode='623', url=link, title='623: Test')
        xml = f'<rss><channel><item><title>623: Test</title><link>{link}</link><description><![CDATA[<a href="{URL}/?utm_medium=x">link</a>]]></description></item></channel></rss>'.encode()
        with patch.object(daily, 'listing', return_value={}) as fetch:
            self.assertEqual(daily.discover(p, xml, [], [main]), ([], ['623']))
            fetch.return_value = daily.cards(page())
            self.assertEqual(daily.discover(p, xml, [main], []), ([fetch.return_value['179845197']], []))
            for broken in [xml.replace(b'179845197', b'179845198'), xml.replace(b'www.patreon.com', b'other.org')]:
                self.assertEqual(daily.discover(p, broken, [main], []), ([], ['623']))
            fetch.reset_mock()
            self.assertEqual(daily.discover(p, xml, [main, dict(episode='623.5', url=URL)], []), ([], []))
            fetch.assert_not_called()

    def test_daily_never_calls_legacy_discovery(self):
        import nadgryzieni_pipeline as p
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, NADGRYZIENI_RUN_KIND='daily'), \
                patch.object(p, 'fetch_rss', return_value=b'<rss><channel/></rss>'), \
                patch.object(p, '_recover_publication_journal'), \
                patch.object(p, 'fetch_patreon_posts', return_value=[]) as legacy:
            with self.assertRaisesRegex(ValueError, 'Incomplete RRN'):
                p.run_pipeline(dry=True)
            legacy.assert_not_called()

    def test_daily_recovers_pending_before_fetch(self):
        import nadgryzieni_pipeline as p
        from unittest.mock import patch
        import os
        order = []
        with patch.dict(os.environ, NADGRYZIENI_RUN_KIND='daily'), \
                patch.object(p, 'acquire_pipeline_lock', return_value=True), \
                patch.object(p, 'release_pipeline_lock'), \
                patch.object(p, '_recover_publication_journal'), \
                patch.object(p, '_read_retry_state', return_value={'pending': True}), \
                patch.object(p, '_run_main_locked', side_effect=lambda **kw: order.append(kw['run_kind']) or 0):
            p.main()
        self.assertEqual(order, ['retry', 'primary'])
