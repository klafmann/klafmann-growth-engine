import datetime
import json
import os
import pathlib
import re
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).parent


def api(endpoint, **params):
    request = urllib.request.Request(
        'https://www.googleapis.com/youtube/v3/' + endpoint + '?' + urllib.parse.urlencode(params),
        headers={'X-Goog-Api-Key': os.environ['YOUTUBE_API_KEY']},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise SystemExit(f'YouTube {endpoint} request failed (HTTP {error.code}).') from None


def get_library(channel):
    channels = api('channels', part='contentDetails', id=channel)['items']
    if not channels:
        raise SystemExit('The configured YouTube channel was not found.')
    playlist = channels[0]['contentDetails']['relatedPlaylists']['uploads']
    params = {'part': 'contentDetails', 'playlistId': playlist, 'maxResults': 50}
    video_ids = []
    while True:
        page = api('playlistItems', **params)
        video_ids.extend(item['contentDetails']['videoId'] for item in page['items'])
        if not page.get('nextPageToken'):
            break
        params['pageToken'] = page['nextPageToken']
    public = []
    for offset in range(0, len(video_ids), 50):
        batch = api('videos', part='snippet,statistics,status', id=','.join(video_ids[offset:offset + 50]))['items']
        for video in batch:
            status = video['status']
            if status['privacyStatus'] != 'public' or not status.get('embeddable'):
                continue
            snippet = video['snippet']
            public.append({'id': video['id'], 'title': snippet['title'],
                           'views': int(video['statistics'].get('viewCount', 0)),
                           'description': snippet.get('description', ''), 'tags': snippet.get('tags', [])})
    return public


def run():
    if not os.environ.get('YOUTUBE_API_KEY'):
        raise SystemExit('Set the YOUTUBE_API_KEY repository secret before running SEO.')
    config = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
    channel = config['channel']
    public = get_library(channel)
    results = []
    for keyword in config['keywords']:
        items = api('search', part='snippet', type='video', q=keyword, maxResults=25,
                    regionCode='HK', relevanceLanguage='zh-Hant')['items']
        matches = [{'rank': rank, 'title': item['snippet']['title'], 'videoId': item['id']['videoId'],
                    'channel': item['snippet']['channelTitle'], 'own': item['snippet']['channelId'] == channel}
                   for rank, item in enumerate(items, start=1)]
        results.append({'keyword': keyword, 'matches': matches})
    opportunities = []
    for video in sorted(public, key=lambda entry: -entry['views'])[:50]:
        checks = []
        if not re.search(r'https?://', video['description']):
            checks.append('Missing description URL')
        if not video['tags']:
            checks.append('No tags')
        opportunities.append({**{key: video[key] for key in ('id', 'title', 'views')}, 'checks': checks})
    day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    report = {'date': day, 'search': results, 'opportunities': opportunities}
    (ROOT / 'data').mkdir(exist_ok=True)
    (ROOT / 'data' / f'{day}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    library = [{key: video[key] for key in ('id', 'title')} for video in public]
    (ROOT / 'docs' / 'videos.json').write_text(json.dumps(library, ensure_ascii=False), encoding='utf-8')
    print(f'Generated SEO snapshot for {len(results)} keywords and synced {len(public)} public, embeddable videos.')


if __name__ == '__main__':
    run()
