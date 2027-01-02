import smtplib
import datetime
import re
import requests
import xml.etree.ElementTree as ET
import urllib.parse
from bs4 import BeautifulSoup
import unicodedata
import json
import sys
import os
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo
from googlenewsdecoder import gnewsdecoder
import subprocess
import pandas as pd
import io

from epl_analytics import fetch_epl_xg_form, fetch_epl_head_to_head, fetch_epl_injuries, fetch_epl_team_metrics, fetch_epl_xpts_rankings

import football_analytics as football_news

import baseball_analytics as baseball_news

import hockey_analytics

import basketball_analytics

# --- PERSONAL DATA CREDENTIALS ---
SENDER_EMAIL = "jblum4242@gmail.com"
SENDER_PASSWORD = "lzygskznkqcejpva"

ODDS_API_KEY = "c309fe5bbfddf608017dafd09997ee95"

_SCRIPT_START = time.time()

def log_step(label, step_start=None):
    now_str = datetime.datetime.now(ZoneInfo("America/New_York")).strftime("%I:%M:%S %p")
    if step_start is not None:
        print(f"⏱️ [{now_str}] {label} ({time.time() - step_start:.1f}s | Total: {time.time() - _SCRIPT_START:.1f}s)")
    else:
        print(f"▶️ [{now_str}] {label}")
    return time.time()

def get_sports_date(dt):
    """Treats games tipping off between 12:00 AM and 2:59 AM ET as part of the current night's slate."""
    return (dt - datetime.timedelta(hours=3)).date()


def get_active_leagues():
    """Dynamically returns leagues that are currently in season based on the current date."""
    now = datetime.datetime.now()
    month = now.month
    
    active_leagues = {}
    
    # 1. NFL
    if month >= 8 or month <= 2:
        active_leagues["NFL"] = "americanfootball_nfl"
        
    # 2. NCAAB
    if month >= 11 or month <= 4:
        active_leagues["NCAAB"] = "basketball_ncaab"
        
    # 3. NBA
    if month >= 10 or month <= 6:
        active_leagues["NBA"] = "basketball_nba"
        
    # 4. NCAAF
    if month >= 8 or month <= 1:
        active_leagues["NCAAF"] = "americanfootball_ncaaf"
        
    # 5. EPL
    if month >= 8 or month <= 5:
        active_leagues["EPL"] = "soccer_epl"
        
    # 6. NHL
    if month >= 10 or month <= 6:
        active_leagues["NHL"] = "icehockey_nhl"
        
    # 7. MLB
    if 3 <= month < 11:
        active_leagues["MLB"] = "baseball_mlb"
        
    return active_leagues

# Initialize the mapping dynamically when the script runs
LEAGUE_MAPPING = get_active_leagues()

# --- NEW: Master ESPN API Routing Map ---
ESPN_SPORT_MAP = {
    "nba": "basketball/nba", 
    "nhl": "hockey/nhl", 
    "mlb": "baseball/mlb", 
    "nfl": "football/nfl",
    "epl": "soccer/eng.1",
    "ncaaf": "football/college-football",
    "ncaab": "basketball/mens-college-basketball"
}


SYSTEM_LOGS = []

def fetch_live_odds_clean(sport_key):
    url = f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds"
    params = {
        "apiKey": ODDS_API_KEY, 
        "regions": "us", 
        "markets": "h2h,spreads,totals", 
        "bookmakers": "fanduel,draftkings,betmgm,caesars", 
        "oddsFormat": "american"
    }
    try:
        res = requests.get(url, params=params, timeout=10)
        
        remaining = res.headers.get("x-requests-remaining")
        last_cost = res.headers.get("x-requests-last")
        
        if remaining:
            print(f"📊 Odds API quota remaining: {remaining} (Cost: {last_cost})")
            
        if res.status_code == 200:
            return res.json()
        else:
            print(f"⚠️ Odds API Error [{sport_key}]: HTTP {res.status_code} - {res.text}")
    except Exception as e:
        print(f"Odds API Connection Error: {e}")
    return None  # <-- Changed from [] to None so failures aren't cached!


        
def fetch_team_news(search_query, max_articles=3):
    """Fetches news links using Google News RSS, strictly filtering for recency with a fallback."""
    encoded_query = urllib.parse.quote(search_query)
    url = f"https://news.google.com/rss/search?q={encoded_query}&hl=en-US&gl=US&ceid=US:en"
    
    # --- UPGRADE: Use a full, modern browser User-Agent to avoid getting flagged as a bot ---
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    }
    
    articles = []
    fallback_articles = []  # --- STEP 1: Fallback list created ---
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    
    try:
        res = requests.get(url, headers=headers, timeout=10)
        
        if res.status_code == 200:
            root = ET.fromstring(res.content)
            for item in root.findall('./channel/item'):
                title = item.find('title').text
                
                # --- STEP 2: Title cleaning & filtering ---
                title_lower = title.lower()
                generic_phrases = ["official site of the national football league", "nfl.com", "espn", "yahoo sports","delaware online","delawareonline","the news journal"]
                if any(bad in title_lower for bad in generic_phrases):
                    continue
                    
                if " - " in title:
                    title = " - ".join(title.split(" - ")[:-1])
                    
                raw_link = item.find('link').text 
                direct_link = get_direct_article_url(raw_link)
                article_obj = {'title': title, 'link': direct_link}
                
                # Always save top valid stories to fallback list
                if len(fallback_articles) < max_articles:
                    fallback_articles.append(article_obj)

                # --- STEP 3: Check age for primary list ---
                pub_date_str = item.find('pubDate').text
                try:
                    pub_dt = datetime.datetime.strptime(pub_date_str, "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=datetime.timezone.utc)
                    age_hours = (now_utc - pub_dt).total_seconds() / 3600
                except:
                    age_hours = 0
                
                # Strict age limit for primary selection
                if age_hours > 72:
                    continue
                    
                articles.append(article_obj)
                
                if len(articles) == max_articles:
                    break
        else:
            err_msg = f"Google News blocked '{search_query}' (HTTP {res.status_code})"
            print(f"⚠️ {err_msg}")
            SYSTEM_LOGS.append(err_msg)
            
    except Exception as e:
        err_msg = f"Google News error for '{search_query}': {e}"
        print(err_msg)
        SYSTEM_LOGS.append(err_msg)
        
    # --- STEP 4: Fallback check right before returning ---
    if not articles and fallback_articles:
        print(f"ℹ️ No stories within age limit for '{search_query}'. Returning top RSS fallback articles.")
        return fallback_articles
        
    return articles

def get_direct_article_url(google_url):
    """Uses the dedicated decoder package to bypass Google's encrypted tokens, with a polite delay."""
    if not google_url.startswith("https://news.google.com"):
        return google_url
        
    try:
        time.sleep(0.5)
        result = gnewsdecoder(google_url)
        if result.get("status"):
            return result["decoded_url"]
        else:
            print(f"Decoder failed (Rate Limited?): {result.get('message', 'Unknown error')}")
    except Exception as e:
        print(f"Decoder error: {e}")
        
    return google_url

_NEWS_CACHE_FILE = r"C:\Users\jblum\Python\SportsNewsletter\news_cache.json"
_NEWS_CACHE = {}
if os.path.exists(_NEWS_CACHE_FILE):
    try:
        with open(_NEWS_CACHE_FILE, "r", encoding="utf-8") as _f:
            _NEWS_CACHE = json.load(_f)
    except Exception:
        _NEWS_CACHE = {}

def fetch_game_previews(away_team, home_team, max_articles=3):
    today_key = datetime.datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    cache_key = f"{today_key}:{away_team} vs {home_team}"

    # Return cached decoded links unless --news is explicitly passed
    if "--news" not in sys.argv and cache_key in _NEWS_CACHE:
        return _NEWS_CACHE[cache_key]

    encoded_query = urllib.parse.quote(f"{away_team} {home_team} game preview")
    url = f"https://news.google.com/rss/search?q={encoded_query}&hl=en-US&gl=US&ceid=US:en"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    articles = []
    clickbait_phrases = ["how to watch", "where to watch", "what channel", "what time is", "tv schedule"]
    
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            root = ET.fromstring(res.content)
            for item in root.findall('./channel/item'):
                title = item.find('title').text
                title_lower = title.lower()
                if any(bad in title_lower for bad in clickbait_phrases):
                    continue
                if " - " in title:
                    title = " - ".join(title.split(" - ")[:-1])
                raw_link = item.find('link').text
                direct_link = get_direct_article_url(raw_link)
                articles.append({'title': title, 'link': direct_link})
                if len(articles) == max_articles:
                    break
    except Exception as e:
        print(f"Google News Fetch Error: {e}")

    # Prune old dates and save to disk
    _NEWS_CACHE[cache_key] = articles
    try:
        pruned = {k: v for k, v in _NEWS_CACHE.items() if k.startswith(today_key)}
        with open(_NEWS_CACHE_FILE, "w", encoding="utf-8") as _f:
            json.dump(pruned, _f)
    except Exception:
        pass
        
    return articles

def _fetch_action_network_consensus(league):
    from curl_cffi import requests as cffi_requests

    consensus_list = []
    league_str = league.lower()
    valid_slugs = {"nfl", "ncaaf", "nba", "ncaab", "nhl", "mlb"}
    if league_str not in valid_slugs:
        return consensus_list

    url = f"https://api.actionnetwork.com/web/v2/scoreboard/{league_str}?bookIds=15&periods=event"
    market_order = ("moneyline", "spread") if league_str in ("nhl", "mlb") else ("spread", "moneyline")

    try:
        res = cffi_requests.get(url, impersonate="chrome", timeout=12)
        if res.status_code == 200:
            games = res.json().get("games") or []
            for g in games:
                team_map = {
                    t.get("id"): (t.get("full_name") or t.get("display_name") or t.get("abbr") or "").lower().strip()
                    for t in (g.get("teams") or [])
                    if t.get("id") is not None
                }
                event_markets = (g.get("markets") or {}).get("15", {}).get("event") or {}

                for market_key in market_order:
                    outcomes = event_markets.get(market_key) or []
                    away_name = home_name = ""
                    away_pct = home_pct = None

                    for item in outcomes:
                        side = item.get("side")
                        pct = ((item.get("bet_info") or {}).get("tickets") or {}).get("percent")
                        team_name = team_map.get(item.get("team_id"), "")
                        if side == "away":
                            away_name, away_pct = team_name, pct
                        elif side == "home":
                            home_name, home_pct = team_name, pct

                    if (
                        away_name and home_name
                        and away_pct is not None and home_pct is not None
                        and (float(away_pct) + float(home_pct)) > 0
                    ):
                        consensus_list.append({
                            "away_abbr": away_name,
                            "home_abbr": home_name,
                            "away_pct": f"{int(round(float(away_pct)))}%",
                            "home_pct": f"{int(round(float(home_pct)))}%",
                        })
                        break
    except Exception as e:
        print(f"Action Network Fallback Error for {league}: {e}")

    return consensus_list


def fetch_covers_consensus(league):
    consensus_list = []
    league_str = league.lower()

    # 1. Try Covers first
    url = f"https://contests.covers.com/consensus/topconsensus/{league_str}/overall"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        res = requests.get(url, headers=headers, timeout=12)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, "html.parser")
            for row in soup.find_all("tr"):
                text = row.get_text(" ", strip=True)
                pcts = re.findall(r"(\d+)%", text)
                if len(pcts) >= 2:
                    team_names = []
                    for img in row.find_all("img"):
                        name = img.get("title") or img.get("alt")
                        if name and "logo" not in name.lower():
                            team_names.append(name.lower().strip())
                    if len(team_names) < 2:
                        for a in row.find_all("a"):
                            title = a.get("title")
                            if title and "matchup" not in title.lower():
                                team_names.append(title.lower().strip())
                    if len(team_names) < 2:
                        texts = [a.get_text(strip=True).lower() for a in row.find_all("a") if a.get_text(strip=True)]
                        if len(texts) >= 2:
                            team_names = texts[:2]
                    if len(team_names) >= 2:
                        consensus_list.append({
                            "away_abbr": team_names[0].replace(" picks", "").replace(" pick", "").strip(),
                            "home_abbr": team_names[1].replace(" picks", "").replace(" pick", "").strip(),
                            "away_pct": f"{pcts[0]}%",
                            "home_pct": f"{pcts[1]}%",
                        })
        else:
            print(f"🚨 COVERS PAUSED/BLOCKED {league.upper()}: HTTP {res.status_code} (Trying Action Network fallback...)")
    except Exception as e:
        print(f"Covers Consensus Error for {league}: {e} (Trying Action Network fallback...)")

    if consensus_list:
        print(f"📊 [COVERS] {league.upper()}: Parsed {len(consensus_list)} matchup(s)")
        return consensus_list

    # 2. Automatic fallback while Covers is down
    consensus_list = _fetch_action_network_consensus(league)
    if consensus_list:
        print(f"📊 [FALLBACK: ACTION NETWORK] {league.upper()}: Parsed {len(consensus_list)} matchup(s)")
        print(f"   Sample: {consensus_list[0]}")
    else:
        print(f"⚠️ [CONSENSUS] {league.upper()}: Both Covers and Action Network returned 0 matchups.")

    return consensus_list

def build_covers_slug(team_name):
    """Deterministically converts Odds API team names into Covers.com URL slugs."""
    # 1. Strip any leading ranking badges e.g. "(12) " or "[AP 5] "
    clean_name = re.sub(r'^(\[.*?\]|\(\d+\))\s*', '', team_name.strip())
    normalized = unicodedata.normalize('NFKD', clean_name).encode('ASCII', 'ignore').decode('utf-8')
    s = normalized.lower().strip()

    # 2. Expand directional prefixes (e.g., "SE Louisiana" -> "Southeastern Louisiana")
    prefix_map = {
        r"^se\b": "southeastern",
        r"^sw\b": "southwestern",
        r"^ne\b": "northeastern",
        r"^nw\b": "northwestern",
    }
    for pattern, replacement in prefix_map.items():
        s = re.sub(pattern, replacement, s)

    # 3. Expand "st" / "st." to "state" (except when at the very start like "St. John's")
    s = re.sub(r'(?<!^)\bst\.?\b', 'state', s)

    # 4. Handle official nickname rebrands where Odds API lags behind Covers
    s = re.sub(r"^long beach state 49ers$", "long beach state beach", s)

    # 5. Replace '&' with '-', strip remaining punctuation, and hyphenate
    s = s.replace("&", "-")
    s = re.sub(r"['\.()]", "", s)
    return re.sub(r"[\s\-]+", "-", s).strip("-")


def fetch_covers_injuries(team_name, league):
    league_upper = league.upper()
    
    if "NBA" in league_upper:
        sport, lg = "basketball", "nba"
    elif "NCAAB" in league_upper:
        sport, lg = "basketball", "ncaab"
    elif "MLB" in league_upper:
        sport, lg = "baseball", "mlb"
    elif "NHL" in league_upper:
        sport, lg = "hockey", "nhl"
    elif "NFL" in league_upper:
        sport, lg = "football", "nfl"
    elif "NCAAF" in league_upper:
        sport, lg = "football", "ncaaf"
    else:
        return []

    slug = build_covers_slug(team_name)
    url = f"https://www.covers.com/sport/{sport}/{lg}/teams/main/{slug}/injuries"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}
    injuries = []
    time.sleep(0.5) 
    
    try:
        res = requests.get(url, headers=headers, timeout=15)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, 'html.parser')
            
            # Find the actual injury table by validating the header columns
            injury_table = None
            for table in soup.find_all('table'):
                headers_text = [th.text.strip().lower() for th in table.find_all('th')]
                
                # Disqualify schedule / results tables
                if any(bad in " ".join(headers_text) for bad in ["opponent", "result", "score"]):
                    continue
                    
                # Ensure it contains columns typical of injury reports
                if any("player" in h or "injury" in h or "status" in h for h in headers_text):
                    injury_table = table
                    break
            
            if injury_table:
                rows = injury_table.find_all('tr')[1:] 
                for row in rows:
                    cols = row.find_all('td')
                    if len(cols) >= 3:  
                        player = cols[0].text.strip()
                        pos = cols[1].text.strip()
                        status_raw = cols[2].text.strip()
                        status_lines = [line.strip() for line in status_raw.split('\n') if line.strip()]
                        status_clean = status_lines[0] if status_lines else status_raw
                        status_clean = status_clean.rstrip('(').strip()
                        date_found = ""
                        months_abbrev = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
                        
                        for cell in cols:
                            for line in cell.text.split('\n'):
                                line_str = line.strip()
                                if any(m in line_str for m in months_abbrev) and len(line_str) < 25:
                                    date_found = line_str.strip('() ')
                                    break
                            if date_found:
                                break
                                
                        if not date_found:
                            date_found = "Reported"
                        
                        injuries.append({"player": player, "pos": pos, "status": status_clean, "date": date_found})
    except Exception as e:
        print(f"Covers Scraping Error for {team_name}: {e}")
        
    return injuries


_ESPN_SCOREBOARD_CACHE = {}

def get_live_espn_score(league_name, matchup_str):
    sport_path = ESPN_SPORT_MAP.get(league_name.lower())
    if not sport_path or not matchup_str: return None, "upcoming"
        
    try:
        if sport_path not in _ESPN_SCOREBOARD_CACHE:
            _ESPN_SCOREBOARD_CACHE[sport_path] = requests.get(
                f"https://site.api.espn.com/apis/site/v2/sports/{sport_path}/scoreboard", timeout=4
            ).json()
        data = _ESPN_SCOREBOARD_CACHE[sport_path]
        
        matchup_lower = matchup_str.lower()
        for event in data.get('events', []):
            if any(team['team']['displayName'].lower() in matchup_lower for team in event['competitions'][0]['competitors']):
                comp = event['competitions'][0]
                espn_state = event['status']['type']['state']
                state_map = {"pre": "upcoming", "in": "in_progress", "post": "completed"}
                derived_status = state_map.get(espn_state, "upcoming")
                detail = event['status']['type']['detail']
                t1, t2 = comp['competitors'][0], comp['competitors'][1]
                score_str = f"🔥 {detail}: {t2['team']['abbreviation']} {t2['score']} @ {t1['team']['abbreviation']} {t1['score']}"
                return score_str, derived_status
    except: pass
    return None, "upcoming"



def fetch_tv_networks(league):
    sport_path = ESPN_SPORT_MAP.get(league.lower())
    tv_map = {}
    
    if not sport_path: 
        return tv_map
        
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport_path}/scoreboard"
    
    try:
        res = requests.get(url, timeout=10)
        if res.status_code == 200:
            data = res.json()
            for event in data.get('events', []):
                try:
                    competitors = event['competitions'][0]['competitors']
                    team_a = competitors[0]['team']['name'].lower()
                    team_b = competitors[1]['team']['name'].lower()
                    broadcasts = event['competitions'][0].get('broadcasts', [])
                    networks = []
                    for b in broadcasts:
                        names = b.get('names', [])
                        networks.extend(names)
                    if networks:
                        network_str = ", ".join(networks)
                        tv_map[f"{team_a} vs {team_b}"] = network_str
                except: continue 
    except Exception as e: print(f"ESPN TV API Error: {e}")
    return tv_map

def filter_college_games(odds_games, league, global_stats=None):
    """Filters NCAAF and NCAAB games to Top 25 teams, Power Conference Head-to-Heads, and Delaware."""
    
    # 1. Fetch the actual AP Top 25 Rankings directly from ESPN
    espn_sport = "basketball/mens-college-basketball" if league.upper() == "NCAAB" else "football/college-football"
    rankings_url = f"http://site.api.espn.com/apis/site/v2/sports/{espn_sport}/rankings"
    top_25_teams = {}
    
    try:
        res = requests.get(rankings_url, timeout=10)
        if res.status_code == 200:
            data = res.json()
            for poll in data.get('rankings', []):
                for rank_item in poll.get('ranks', []):
                    current_rank = rank_item.get('current')
                    team = rank_item.get('team', {})
                    
                    loc = team.get('location', '')
                    mascot = team.get('name', '')
                    
                    if loc and mascot:
                        full_name = f"{loc} {mascot}".strip().lower()
                        top_25_teams[full_name] = current_rank
                        
                        # Store a "St" and "St." variation so the Odds API matches it
                        if "state" in full_name:
                            top_25_teams[full_name.replace("state", "st")] = current_rank
                            top_25_teams[full_name.replace("state", "st.")] = current_rank
                        
                break 
    except Exception as e:
        print(f"⚠️ Could not fetch Top 25 {league} rankings: {e}")

    # 2. Hardcode the Power Conferences to catch all major intra-conference clashes
    power_teams = {
        "alabama", "arkansas", "auburn", "florida", "georgia", "kentucky", "lsu", "mississippi state", 
        "missouri", "oklahoma", "ole miss", "south carolina", "tennessee", "texas", "texas a&m", "vanderbilt",
        "illinois", "indiana", "iowa", "maryland", "michigan", "michigan state", "minnesota", "nebraska", 
        "northwestern", "ohio state", "oregon", "penn state", "purdue", "rutgers", "ucla", "usc", "washington", "wisconsin",
        "arizona", "arizona state", "baylor", "byu", "cincinnati", "colorado", "houston", "iowa state", "kansas", 
        "kansas state", "oklahoma state", "tcu", "texas tech", "ucf", "utah", "west virginia",
        "boston college", "california", "clemson", "duke", "florida state", "georgia tech", "louisville", "miami", 
        "nc state", "north carolina", "pittsburgh", "smu", "stanford", "syracuse", "virginia", "virginia tech", "wake forest",
        "notre dame"
    }

    if league.upper() == "NCAAB":
        power_teams.update({
            "butler", "uconn", "connecticut", "creighton", "depaul", "georgetown", "marquette", "providence", "st. john's", "seton hall", "villanova", "xavier"
        })

    modifiers = [
        "eastern", "western", "central", "northern", "southern", "gulf", "middle", 
        "state", "st.", "st", "tech", "a&m", "ohio", "oh", "north", "south", 
        "east", "west", "n", "s", "e", "w", "ne", "nw", "se", "sw",
        "pine bluff", "cal", "christian", "atlantic", "arkansas",
        "corpus christi", "little rock", "monroe", "lafayette", "arlington", "san antonio", "el paso",
        "int'l", "intl", "international"
    ]

    def is_clean_school_match(base_school, full_team_str):
        """Checks if base_school is inside full_team_str without any unshared regional modifiers."""
        # Standardize 'st' / 'st.' to 'state' so "Michigan St" matches "michigan state"
        b_clean = re.sub(r'(?<!^)\bst\.?\b', 'state', base_school.lower().strip())
        f_clean = re.sub(r'(?<!^)\bst\.?\b', 'state', full_team_str.lower().strip())

        if not re.search(rf'(?<!\w){re.escape(b_clean)}(?!\w)', f_clean):
            return False

        for mod in modifiers:
            mod_clean = re.sub(r'(?<!^)\bst\.?\b', 'state', mod)
            in_full = bool(re.search(rf'(?<!\w){re.escape(mod_clean)}(?!\w)', f_clean))
            in_base = bool(re.search(rf'(?<!\w){re.escape(mod_clean)}(?!\w)', b_clean))
            if in_full and not in_base:
                return False
        return True

    is_ncaaf_postseason = (
        league.upper() == "NCAAF"
        and datetime.datetime.now(ZoneInfo("America/New_York")).month in (12, 1)
    )

    filtered_games = []
    
    for game in odds_games:
        away = game.get('away_team', '').lower().strip()
        home = game.get('home_team', '').lower().strip()
        
        if not away or not home:
            continue

        away_rank_str = ""
        home_rank_str = ""
        
        for t_name, t_rank in top_25_teams.items():
            if not away_rank_str and is_clean_school_match(t_name, away):
                away_rank_str = f"({t_rank}) "
            if not home_rank_str and is_clean_school_match(t_name, home):
                home_rank_str = f"({t_rank}) "

        game['away_rank'] = away_rank_str
        game['home_rank'] = home_rank_str

        # Rule 0: Include ALL NCAAF games from Dec 1 through Jan 31 (Conf. Championships & Bowls)
        if is_ncaaf_postseason:
            filtered_games.append(game)
            continue      
            
        # Rule 1: Always include Delaware (without matching Delaware State)
        if is_clean_school_match("delaware", away) or is_clean_school_match("delaware", home):
            filtered_games.append(game)
            continue
            
        # Rule 2: Does the game involve a Top 25 AP team?
        if bool(away_rank_str or home_rank_str):
            filtered_games.append(game)
            continue
            
        # Rule 2b: Does the game involve a Top 25 KenPom/EPA team?
        if global_stats:
            _, away_kp = get_league_badge_and_val(away, league, global_stats)
            _, home_kp = get_league_badge_and_val(home, league, global_stats)
            if away_kp <= 25 or home_kp <= 25:
                filtered_games.append(game)
                continue
            
        # Rule 3: Are BOTH teams in the Power Conferences?
        away_is_power = any(is_clean_school_match(p, away) for p in power_teams)
        home_is_power = any(is_clean_school_match(p, home) for p in power_teams)
        
        if away_is_power or home_is_power:
            filtered_games.append(game)
            
    return filtered_games

_LAST5_CACHE_FILE = r"C:\Users\jblum\Python\SportsNewsletter\last5_cache.json"
_LAST5_CACHE = {}
if os.path.exists(_LAST5_CACHE_FILE):
    try:
        with open(_LAST5_CACHE_FILE, "r", encoding="utf-8") as _f:
            _LAST5_CACHE = json.load(_f)
    except Exception:
        _LAST5_CACHE = {}


def fetch_last_5_games(team_name, league):
    league_str = league.lower()
    if league_str in ["nba", "ncaab"]:
        sport = "basketball"
    elif league_str == "nhl":
        sport = "hockey"
    elif league_str in ["nfl", "ncaaf"]:
        sport = "football"
    else:
        sport = "baseball"
        
    team_slug = build_covers_slug(team_name)
    today_key = datetime.datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    cache_key = f"{today_key}:{league_str}:{team_slug}"

    # Return cached Last 5 logs for today unless --full is explicitly passed
    if "--full" not in sys.argv and cache_key in _LAST5_CACHE:
        return _LAST5_CACHE[cache_key]

    url = f"https://www.covers.com/sport/{sport}/{league_str}/teams/main/{team_slug}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    last_5 = []
    time.sleep(0.5)
    
    try:
        res = requests.get(url, headers=headers, timeout=15)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, 'html.parser')
            tables = soup.find_all('table')
            past_results_table = None
            
            for tbl in tables:
                headers_text = [th.text.strip().upper() for th in tbl.find_all('th') if th.text]
                has_score = any(h in headers_text for h in ['SCORE', 'RESULT'])
                has_line = any(h in headers_text for h in ['ATS', 'ML', 'SPREAD', 'LINE'])
                has_total = any(h in headers_text for h in ['O/U', 'TOTAL', 'OU'])
                
                if (has_score and (has_line or has_total)) or ('OPPONENT' in headers_text and has_score):
                    # Combine the nearest ~20 visible text elements immediately preceding the table
                    prev_texts = [
                        t.strip().lower() for t in tbl.find_all_previous(string=True, limit=20) 
                        if len(t.strip()) > 2
                    ]
                    combined_text = " ".join(prev_texts)
                    
                    # 1. Skip Preseason / Exhibition tables
                    if 'pre season' in combined_text or 'preseason' in combined_text:
                        continue
                        
                    # 2. Skip past seasons (blocks anything labeled with last year's '2025' or older)
                    if '2025' in combined_text or '2024' in combined_text or '2023' in combined_text:
                        continue

                    past_results_table = tbl
                    break
                    
            if past_results_table:
                rows = past_results_table.find_all('tr')[1:] 
                for row in rows:
                    cols = row.find_all('td')
                    
                    if len(cols) >= 3:
                        # Extract text with spaces to separate hidden spans, then chop off anything from "Week" onward
                        raw_date = cols[0].get_text(" ", strip=True).split("Week")[0].strip()
                        
                        if " @ " in raw_date:
                            date_str = raw_date.split(" @ ")[0].strip()
                        elif " vs " in raw_date:
                            date_str = raw_date.split(" vs ")[0].strip()
                        else:
                            date_str = " ".join(raw_date.split()[:2])
                        
                        opponent = cols[1].text.strip()
                        result = cols[2].text.strip()
                        ats = cols[3].text.strip() if len(cols) > 3 else "-"
                        ou = cols[4].text.strip() if len(cols) > 4 else "-"
                        
                        last_5.append({"date": date_str, "opp": opponent, "result": result, "ats": ats, "ou": ou})
                        
                        if len(last_5) == 5:
                            break
    except Exception as e:
        print(f"Last 5 Games Scraping Error for {team_name}: {e}")

    # Cache non-empty results for the rest of the day (prune old dates)
    if last_5:
        _LAST5_CACHE[cache_key] = last_5
        try:
            pruned = {k: v for k, v in _LAST5_CACHE.items() if k.startswith(today_key)}
            with open(_LAST5_CACHE_FILE, "w", encoding="utf-8") as _f:
                json.dump(pruned, _f)
        except Exception:
            pass
        
    return last_5


def build_last_5_html(team_name, last_5_data):
    if not last_5_data: return f"<div style='margin-bottom: 8px;'><span style='color: #a0aec0; font-size: 11px;'>No recent data available for {team_name}.</span></div>"
    html = f"<div style='margin-top: 10px; margin-bottom: 10px;'>"
    html += f"<strong style='font-size: 12px; color: #2d3748;'>{team_name} - Last 5:</strong>"
    html += f"<table style='width: 100%; font-size: 11px; text-align: left; border-collapse: collapse; margin-top: 4px;'>"
    html += f"<tr style='background-color: #edf2f7; color: #4a5568;'> <th style='padding: 3px;'>Date</th> <th style='padding: 3px;'>Opp</th> <th style='padding: 3px;'>Score</th> <th style='padding: 3px;'>ATS / ML</th> <th style='padding: 3px;'>O/U</th> </tr>"
    for game in last_5_data:
        html += f"<tr style='border-bottom: 1px solid #e2e8f0;'>"
        html += f"<td style='padding: 3px;'>{game['date']}</td>"
        html += f"<td style='padding: 3px;'>{game['opp']}</td>"
        html += f"<td style='padding: 3px;'>{game['result']}</td>"
        ats_color = "#38a169" if "W" in game['ats'] else "#e53e3e" if "L" in game['ats'] else "#718096"
        html += f"<td style='padding: 3px; color: {ats_color}; font-weight: bold;'>{game['ats']}</td>"
        html += f"<td style='padding: 3px;'>{game['ou']}</td>"
        html += f"</tr>"
    html += "</table></div>"
    return html

def build_xg_form_html(team_name, xg_data, metrics=None):
    if not xg_data:
        return f"<div style='margin-bottom: 8px;'><span style='color: #a0aec0; font-size: 11px;'>No advanced xG data available for {team_name}.</span></div>"
        
    wins = sum(1 for m in xg_data if m['result'].upper() == 'W')
    draws = sum(1 for m in xg_data if m['result'].upper() == 'D')
    losses = sum(1 for m in xg_data if m['result'].upper() == 'L')
    record_str = f" [Record: {wins}-{draws}-{losses}]"
    
    # Optional KenPom badge if metrics are passed
    metrics_str = ""
    if metrics:
        luck_color = "#38a169" if metrics['luck'] >= 0 else "#e53e3e"
        xg = metrics.get('xg', 0.0)
        xga = metrics.get('xga', 0.0)
        xg_diff = metrics.get('xg_diff', xg - xga)
        xgd_color = "#38a169" if xg_diff >= 0 else "#e53e3e"
        metrics_str = (
            f" | <span style='font-size: 10px; color: #4a5568;'>"
            f"Season xG/xGA: <b>{xg:.1f}-{xga:.1f}</b> (<b style='color: {xgd_color};'>{xg_diff:+.1f}</b>) | "
            f"xPts Luck: <b style='color: {luck_color};'>{metrics['luck']:+.1f}</b></span>"
        )
        
    html = f"<div style='margin-top: 10px; margin-bottom: 10px;'>"
    html += f"<strong style='font-size: 12px; color: #2d3748;'>{team_name} - Last 5 (Advanced xG):</strong><span style='font-size: 11px; color: #718096; font-weight: bold;'>{record_str}</span>{metrics_str}"
    html += f"<table style='width: 100%; font-size: 11px; text-align: left; border-collapse: collapse; margin-top: 4px;'>"
    html += f"<tr style='background-color: #e6fffa; color: #234e52;'> <th style='padding: 3px;'>Date</th> <th style='padding: 3px;'>Venue</th> <th style='padding: 3px;'>Opp</th> <th style='padding: 3px;'>Result</th> <th style='padding: 3px;'>Score</th> <th style='padding: 3px;'>xG</th> <th style='padding: 3px;'>xGA</th> </tr>"
    
    total_xg = 0.0
    total_xga = 0.0
    count = len(xg_data)
    
    for match in xg_data:
        xg = float(match['xG'])
        xga = float(match['xGA'])
        total_xg += xg
        total_xga += xga
        
        html += f"<tr style='border-bottom: 1px solid #e2e8f0;'>"
        html += f"<td style='padding: 3px;'>{match['date']}</td>"
        html += f"<td style='padding: 3px; font-weight: bold;'>{match['venue']}</td>"
        html += f"<td style='padding: 3px;'>{match['opponent']}</td>"
        
        res = match['result'].upper()
        res_color = "#38a169" if res == "W" else "#e53e3e" if res == "L" else "#718096"
        html += f"<td style='padding: 3px; color: {res_color}; font-weight: bold;'>{res}</td>"
        
        html += f"<td style='padding: 3px;'>{match['scored']}-{match['missed']}</td>"
        
        xg_color = "#38a169" if xg > xga else "#e53e3e"
        html += f"<td style='padding: 3px; font-weight: bold; color: {xg_color};'>{xg:.2f}</td>"
        html += f"<td style='padding: 3px;'>{xga:.2f}</td>"
        html += f"</tr>"
        
    avg_xg = total_xg / count if count > 0 else 0.0
    avg_xga = total_xga / count if count > 0 else 0.0
    net_diff = avg_xg - avg_xga
    net_color = "#38a169" if net_diff >= 0 else "#e53e3e"
    net_str = f"+{net_diff:.2f}" if net_diff > 0 else f"{net_diff:.2f}"
    
    html += f"<tr style='background-color: #f7fafc; font-weight: bold; border-top: 2px solid #cbd5e0;'>"
    html += f"<td colspan='3' style='padding: 4px; color: #4a5568;'>Last 5 Averages (Net: <span style='color: {net_color};'>{net_str}</span>):</td>"
    html += f"<td colspan='2' style='padding: 4px;'></td>"
    html += f"<td style='padding: 4px; color: #2b6cb0;'>{avg_xg:.2f}</td>"
    html += f"<td style='padding: 4px; color: #c53030;'>{avg_xga:.2f}</td>"
    html += f"</tr>"
    
    html += "</table></div>"
    return html

def build_fanmatch_table_html(fm_games):
    """Renders the Top 5 KenPom FanMatch games by Thrill Score for the NCAAB tab."""
    if not fm_games:
        return ""

    rows_html = ""
    for g in fm_games:
        v_team = g.get("Visitor", "")
        h_team = g.get("Home", "")
        v_rank = g.get("VisitorRank", "")
        h_rank = g.get("HomeRank", "")

        v_pred = float(g.get("VisitorPred") or 0)
        h_pred = float(g.get("HomePred") or 0)
        h_wp = float(g.get("HomeWP") or 50)
        tempo = round(float(g.get("PredTempo") or 0))
        thrill = float(g.get("ThrillScore") or 0)

        sep = "at" if str(g.get("Location", "")).strip().lower() == "home" else "vs."

        if h_pred >= v_pred:
            pred_str = f"<b>{h_team}</b> {round(h_pred)}-{round(v_pred)} ({round(h_wp)}%) <span style='color:#64748b;'>[{tempo}]</span>"
        else:
            pred_str = f"<b>{v_team}</b> {round(v_pred)}-{round(h_pred)} ({round(100 - h_wp)}%) <span style='color:#64748b;'>[{tempo}]</span>"

        badge_bg = "#16a34a" if thrill >= 75 else "#22c55e" if thrill >= 60 else "#eab308"

        rows_html += (
            f"<tr style='border-bottom: 1px solid #f1f5f9;'>"
            f"<td style='padding: 8px 10px;'>"
            f"<span style='color:#0284c7; font-weight:800; font-size:10px;'>({v_rank})</span> <b>{v_team}</b> {sep} "
            f"<span style='color:#0284c7; font-weight:800; font-size:10px;'>({h_rank})</span> <b>{h_team}</b>"
            f"</td>"
            f"<td style='padding: 8px 10px; font-size: 12px; color: #334155;'>{pred_str}</td>"
            f"<td style='padding: 8px 10px; text-align: center;'>"
            f"<span style='background:{badge_bg}; color:#ffffff; font-weight:800; padding: 3px 8px; border-radius: 6px; font-size: 11px;'>"
            f"{thrill:.1f}</span>"
            f"</td>"
            f"</tr>"
        )

    return (
        "<div class='card-container'>"
        "<div style='display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px;'>"
        "  <h3 style='margin: 0; color: #1e293b; font-size: 15px;'>🔥 Top 5 Games Today (KenPom FanMatch)</h3>"
        "  <a href='https://kenpom.com/fanmatch.php' target='_blank' style='font-size: 12px; color: #2563eb; text-decoration: none; font-weight: 600;'>Full FanMatch ↗</a>"
        "</div>"
        "<table style='width: 100%; border-collapse: collapse; font-size: 12px; text-align: left;'>"
        "<tr style='background-color: #f8fafc; color: #64748b; font-size: 11px; text-transform: uppercase;'>"
        "  <th style='padding: 6px 10px;'>Matchup</th>"
        "  <th style='padding: 6px 10px;'>KenPom Prediction</th>"
        "  <th style='padding: 6px 10px; text-align: center;'>Thrill Score</th>"
        "</tr>"
        f"{rows_html}"
        "</table></div>"
    )

def build_h2h_html(h2h_data):
    if not h2h_data:
        return ""
        
    html = f"<div style='margin-top: 10px; margin-bottom: 12px;'>"
    html += f"<strong style='font-size: 12px; color: #2d3748;'>Last 2 Head-to-Head Meetings:</strong>"
    html += f"<table style='width: 100%; font-size: 11px; text-align: left; border-collapse: collapse; margin-top: 4px;'>"
    html += f"<tr style='background-color: #edf2f7; color: #2d3748;'> <th style='padding: 3px;'>Date</th> <th style='padding: 3px;'>Matchup</th> <th style='padding: 3px;'>Score</th> <th style='padding: 3px;'>xG Split</th> </tr>"
    
    for match in h2h_data:
        html += f"<tr style='border-bottom: 1px solid #e2e8f0;'>"
        html += f"<td style='padding: 3px;'>{match['date']}</td>"
        html += f"<td style='padding: 3px; font-weight: bold;'>{match['venue']}</td>"
        html += f"<td style='padding: 3px;'>{match['score_a']} - {match['score_b']}</td>"
        html += f"<td style='padding: 3px;'>{match['xg_a']:.2f} - {match['xg_b']:.2f}</td>"
        html += f"</tr>"
        
    html += "</table></div>"
    return html

def build_injury_table_html(team_name, injury_data):
    if not injury_data: return ""
    html = f"<div style='margin-top: 10px; margin-bottom: 10px; font-family: -apple-system, BlinkMacSystemFont, \"Segoe UI\", Roboto, Arial, sans-serif;'>"
    html += f"<strong style='font-size: 12px; color: #e53e3e;'>📋 {team_name} Injuries:</strong>"
    html += f"<table style='width: 100%; font-size: 11px; text-align: left; border-collapse: collapse; margin-top: 4px;'>"
    html += (f"<tr style='background-color: #fff5f5; color: #c53030; font-weight: bold;'>"
             f"  <th style='padding: 4px 3px; border-bottom: 1px solid #fed7d7;'>Player</th>"
             f"  <th style='padding: 4px 3px; border-bottom: 1px solid #fed7d7;'>POS</th>"
             f"  <th style='padding: 4px 3px; border-bottom: 1px solid #fed7d7;'>Status</th>"
             f"  <th style='padding: 4px 3px; border-bottom: 1px solid #fed7d7;'>Date</th></tr>")
    for inj in injury_data:
        player = inj.get('player', 'Unknown Player')
        pos = inj.get('pos', '-') 
        status = inj.get('status', 'No details')
        date = inj.get('date', 'Reported')
        html += f"<tr style='border-bottom: 1px solid #e2e8f0; background-color: #ffffff;'>"
        html += f"  <td style='padding: 5px 3px; color: #2d3748; font-weight: bold;'>{player}</td>"
        html += f"  <td style='padding: 5px 3px; color: #4a5568;'>{pos}</td>"
        html += f"  <td style='padding: 5px 3px; color: #4a5568;'>{status}</td>"
        html += f"  <td style='padding: 5px 3px; color: #718096;'>{date}</td></tr>"
    html += "</table></div>"
    return html

def parse_game_metrics(games, covers_data, tv_data, su_data, ats_data, league, global_stats=None):
    parsed_games = []
    if not games or not isinstance(games, list): 
        return parsed_games

    eastern_tz = ZoneInfo("America/New_York")
    now_eastern = datetime.datetime.now(eastern_tz)
    today_date = get_sports_date(now_eastern)
    future_limit = now_eastern + datetime.timedelta(days=7)

    t_inj_total = 0.0
    t_news_total = 0.0

    
       
    for game in games:
        if not game.get("bookmakers"):
            continue

        home_team = game.get("home_team", "Home Team")
        away_team = game.get("away_team", "Away Team")
        
        # --- ADD W/L RECORD LOGIC HERE ---
        def get_rec(t_name):
            t_lower = t_name.lower()
            
            # Robust matching: Checks if City OR Mascot overlaps between the two sources
            def find_match(data_dict):
                for k, v in data_dict.items():
                    k_lower = k.lower()
                    if k_lower in t_lower or t_lower in k_lower:
                        return v
                    mascot = t_lower.split()[-1]
                    if mascot in k_lower and len(mascot) > 3:
                        return v
                return ""

            # --- FIX: Use our bulletproof mapping engine to grab the record ---
            if league.upper() == "NCAAB" and global_stats and "NCAAB" in global_stats:
                kp_data = basketball_analytics._lookup_team_stats(t_name, "NCAAB", global_stats["NCAAB"])
                su = kp_data.get("record", "") if kp_data else ""
            else:
                su = find_match(su_data)
                
            ats = find_match(ats_data)
            
            if league.upper() in ["EPL", "NHL"]: 
                return f"({su})" if su else ""
            if su and ats: return f"({su}, {ats})"
            elif su: return f"({su})"
            elif ats: return f"({ats})"
            return ""

        away_record = get_rec(away_team)
        home_record = get_rec(home_team)

        is_philly = any(p in home_team or p in away_team for p in ["Phili", "76ers", "Phillies", "Flyers"])
        is_phillies_game = any("Philli" in t for t in [home_team, away_team])
        
        pitcher_string = "TBD vs TBD"
        
        commence_time_raw = game.get("commence_time")
        formatted_date = datetime.date.today().strftime("%A, %b %d")
        formatted_time = "TBD"
        local_dt_safe = now_eastern 
        
        if commence_time_raw:
            try:
                utc_dt = datetime.datetime.fromisoformat(commence_time_raw.replace("Z", "+00:00"))
                local_dt = utc_dt.astimezone(eastern_tz)
                local_dt_safe = local_dt
                
                if local_dt > future_limit:
                    continue 
                    
                future_leagues = ["NFL", "NCAAF", "EPL"]
                if today_date.month > 9 or (today_date.month == 9 and today_date.day >= 15):
                    future_leagues.append("MLB")
                    
                if get_sports_date(local_dt) != today_date and league.upper() not in future_leagues:
                    continue 
                
                formatted_date = local_dt.strftime("%A, %b %d")
                formatted_time = local_dt.strftime("%I:%M %p ET")
            except: 
                formatted_time = "Live / Ongoing"
            
        away_pitcher_logs_html = ""
        home_pitcher_logs_html = ""
        if "MLB" in league.upper():
            p_data = baseball_news.fetch_mlb_pitcher_data(away_team, home_team)
            pitcher_string = p_data["string"]
            away_pitcher_logs_html = baseball_news.build_pitcher_logs_html(p_data["away_pitcher_id"], p_data["away_pitcher_name"], p_data["home_team_name"])
            home_pitcher_logs_html = baseball_news.build_pitcher_logs_html(p_data["home_pitcher_id"], p_data["home_pitcher_name"], p_data["away_team_name"])

        # Covers Consensus Matching (Mascot & Full-name Subsequence)
        away_cov, home_cov = "50%", "50%"
        odds_away = away_team.lower()
        odds_home = home_team.lower()
        
        away_mascot = odds_away.split()[-1]
        home_mascot = odds_home.split()[-1]

        for game_split in covers_data:
            cov_away = game_split.get("away_abbr", "").lower()
            cov_home = game_split.get("home_abbr", "").lower()

            is_away_match = (cov_away in odds_away or odds_away in cov_away) or (away_mascot in cov_away)
            is_home_match = (cov_home in odds_home or odds_home in cov_home) or (home_mascot in cov_home)
            
            is_rev_away_match = (cov_home in odds_away or odds_away in cov_home) or (away_mascot in cov_home)
            is_rev_home_match = (cov_away in odds_home or odds_home in cov_away) or (home_mascot in cov_away)

            if is_away_match and is_home_match:
                away_cov = game_split.get("away_pct", "50%")
                home_cov = game_split.get("home_pct", "50%")
                break
            elif is_rev_away_match and is_rev_home_match:
                away_cov = game_split.get("home_pct", "50%")
                home_cov = game_split.get("away_pct", "50%")
                break

        t0 = time.time()
        away_inj_list = fetch_covers_injuries(away_team, league)
        home_inj_list = fetch_covers_injuries(home_team, league)
        t_inj_total += (time.time() - t0)
        away_inj_html = build_injury_table_html(away_team, away_inj_list)
        home_inj_html = build_injury_table_html(home_team, home_inj_list)
        combined_injury_html = away_inj_html + home_inj_html
        if not combined_injury_html:
            combined_injury_html = "<div style='margin-bottom: 10px;'><span style='color: #a0aec0; font-size: 11px;'>No injuries reported.</span></div>"

        network_str = ""
        away_mascot = away_team.split()[-1].lower()
        home_mascot = home_team.split()[-1].lower()
        for t_matchup, net in tv_data.items():
            if away_mascot in t_matchup and home_mascot in t_matchup:
                network_str = net
                break
            
        bookmakers = game.get("bookmakers", [])
        any_book = next((b for b in bookmakers if b.get("key") == "fanduel"), bookmakers[0] if bookmakers else None)
        
        odds_str = "Lines Off Board"
        away_spread, home_spread = "-", "-"
        away_ml, home_ml = "-", "-"
        game_total = "-"

        if any_book and any_book.get("markets"):
            for market in any_book["markets"]:
                outcomes = market.get("outcomes", [])
                m_key = market.get("key")
                
                # Maintain existing odds_str for EPL and generic fallbacks
                if len(outcomes) >= 2:
                    away_line = next((o for o in outcomes if o.get("name") == away_team), None)
                    home_line = next((o for o in outcomes if o.get("name") == home_team), None)
                    draw_line = next((o for o in outcomes if o.get("name", "").lower() in ["draw", "tie"]), None)
                    
                    a_disp = f"{away_line.get('name')} ({away_line.get('price')})" if away_line else f"{away_team}"
                    h_disp = f"{home_line.get('name')} ({home_line.get('price')})" if home_line else f"{home_team}"
                    
                    if m_key == "spreads":
                        a_point = f" {away_line.get('point', '')}" if (away_line and away_line.get('point')) else ""
                        h_point = f" {home_line.get('point', '')}" if (home_line and home_line.get('point')) else ""
                        odds_str = f"[{any_book['title']}] {away_line.get('name')}{a_point} ({away_line.get('price')}) | {home_line.get('name')}{h_point} ({home_line.get('price')})"
                    elif m_key == "h2h" and odds_str == "Lines Off Board":
                        if draw_line:
                            odds_str = f"[{any_book['title']}] {a_disp} | {h_disp} | Draw ({draw_line.get('price')})"
                        else:
                            odds_str = f"[{any_book['title']}] {a_disp} | {h_disp}"

                # New Dashboard Matrix Values
                if m_key == "spreads":
                    for out in outcomes:
                        pt = out.get('point')
                        val = f"+{pt}" if (isinstance(pt, (int, float)) and pt > 0) else str(pt)
                        if out.get('name') == away_team:
                            away_spread = val
                        elif out.get('name') == home_team:
                            home_spread = val
                
                elif m_key == "h2h":
                    for out in outcomes:
                        price = out.get('price')
                        val = f"+{price}" if (isinstance(price, (int, float)) and price > 0) else str(price)
                        if out.get('name') == away_team:
                            away_ml = val
                        elif out.get('name') == home_team:
                            home_ml = val
                            
                elif m_key == "totals":
                    for out in outcomes:
                        if out.get('point'):
                            game_total = str(out.get('point'))
                            break

        # Synchronous News Fetch
        t0 = time.time()
        articles = fetch_game_previews(away_team, home_team)
        t_news_total += (time.time() - t0)
        query_away = away_team.replace(" ", "+")
        query_home = home_team.replace(" ", "+")
        google_search_url = f"https://www.google.com/search?q={query_away}+vs+{query_home}+news&tbm=nws"
        
        filtered_articles = []
        if articles:
            clickbait_phrases = ["how to watch", "where to watch", "what channel", "what time is", "tv schedule"]
            for art in articles:
                title_lower = art['title'].lower()
                if not any(bad in title_lower for bad in clickbait_phrases):
                    filtered_articles.append(art)
                    
        filtered_articles = filtered_articles[:3]
        if filtered_articles:
            news_html = "<ul style='margin: 0; padding-left: 20px;'>"
            for art in filtered_articles:
                display_title = art['title'][:75] + '...' if len(art['title']) > 75 else art['title']
                news_html += f"<li style='margin-bottom: 6px;'><a href='{art['link']}' target='_blank' style='color: #2b6cb0; text-decoration: none; font-size: 12px;'>{display_title}</a></li>"
            news_html += "</ul>"
            news_html += f"<div style='margin-top: 5px; font-size: 11px;'><a href='{google_search_url}' target='_blank' style='color: #4a5568;'>↳ Search all news for this matchup</a></div>"
        else:
            news_html = f"<span style='color: #a0aec0; font-size: 12px;'>No previews available. <a href='{google_search_url}' target='_blank' style='color: #2b6cb0;'>Search Google</a></span>"

        parsed_games.append({
            "matchup": f"{game.get('away_rank', '')}{away_team} vs. {game.get('home_rank', '')}{home_team}",
            "commence_time": commence_time_raw,
            "game_datetime": local_dt_safe,
            "league": league, 
            "odds": odds_str,
            "covers": f"{away_team} ({away_cov}) | {home_team} ({home_cov})",
            "philly_priority": is_philly,
            "is_phillies": is_phillies_game,
            "game_date": formatted_date,
            "tv_info": formatted_time,
            "network": network_str,
            "pitchers": pitcher_string,
            "away_pitcher_logs": away_pitcher_logs_html,
            "home_pitcher_logs": home_pitcher_logs_html,
            "injury_html": combined_injury_html,
            "news_html": news_html,
            "away_spread": away_spread,
            "home_spread": home_spread,
            "away_ml": away_ml,
            "home_ml": home_ml,
            "total": game_total,
            "away_record": away_record,
            "home_record": home_record
        })
    print(f"   ⏱️ [{league}] Breakdown ({len(games)} raw games) -> Covers Injuries: {t_inj_total:.1f}s | Game News: {t_news_total:.1f}s")
    return sorted(parsed_games, key=lambda x: x.get('commence_time', ''))

        
def format_consensus(consensus_str):
    try:
        parts = consensus_str.split("|")
        formatted_parts = []
        for part in parts:
            match = re.search(r"\((\d+)%\)", part)
            if match and int(match.group(1)) >= 75:
                styled_part = f'<span style="color:#e53e3e; font-weight:900; background-color:#ffebeb; border:1px solid #fc8181; padding:2px 6px; border-radius:4px;">🔥 {part.strip()}</span>'
                formatted_parts.append(styled_part)
            else:
                formatted_parts.append(part.strip())
        return " | ".join(formatted_parts)
    except: 
        return consensus_str

def get_league_badge_and_val(team_str, lg, global_stats, fmt="(#{rk}) ", style="font-size: 10px; color: #64748b; font-weight: 700;"):
    t_lower = team_str.lower().strip()
    league_data = (global_stats or {}).get(lg.upper(), {})

    def format_badge(rk):
        badge_text = fmt.format(rk=rk)
        return f"<span style='{style}'>{badge_text}</span>" if style else badge_text

    # --- NBA & NCAAB: Use basketball_analytics bulletproof alias/hyphen lookup ---
    if lg.upper() in ["NBA", "NCAAB"]:
        clean_t = re.sub(r'^\(\d+\)\s*', '', team_str.strip())
        stats_obj = basketball_analytics._lookup_team_stats(clean_t, lg.upper(), league_data)
        if stats_obj:
            rk = stats_obj.get("rank") or stats_obj.get("net_epa_rank")
            if rk and str(rk) not in ["-", ""]:
                return format_badge(rk), int(rk)
        return "", 999

    # --- EPL MATCHING ---
    if lg.upper() == "EPL":
        if t_lower in league_data:
            rk = league_data[t_lower].get("rank")
            if rk: 
                return format_badge(rk), int(rk)
        
        generic_suffixes = ["fc", "afc", "city", "united", "town", "hotspur", "wanderers", "albion"]
        clean_core = " ".join([w for w in t_lower.split() if w not in generic_suffixes])
        
        for k, metrics in league_data.items():
            k_core = " ".join([w for w in k.split() if w not in generic_suffixes])
            if clean_core and (clean_core == k_core or clean_core in k or k_core in t_lower):
                rk = metrics.get("rank")
                if rk: 
                    return format_badge(rk), int(rk)
        return "", 999

    # --- NHL, NFL, NCAAF, NCAAB (American Mascots) ---
    mascot = t_lower.split()[-1] if t_lower else ""
    
    # Regional and directional modifiers that shouldn't be ignored
    modifiers = [
        "eastern", "western", "central", "northern", "southern", "gulf", "middle", 
        "state", "st.", "st", "tech", "a&m", "ohio", "oh", "north", "south", 
        "east", "west", "pine bluff", "cal", "christian", "atlantic", "arkansas",
        "int'l", "intl", "international"
    ]

    # --- 1. CLEAN THE ODDS API NAME EXACTLY ONCE ---
    # Use strict word boundaries so "St." changes to "State", but "State" doesn't mutate
    t_lower = re.sub(r'\bst\.?\b', 'state', t_lower)
    
    if t_lower in ["unc", "n carolina", "n. carolina"]:
        t_lower = "north carolina"
    elif t_lower == "ku":
        t_lower = "kansas"

    # --- DIRECT EXACT / ALIAS MATCH FIRST (Catches all NCAAF_ALIASES & NBA/NCAAB) ---
    clean_exact = re.sub(r'^\(\d+\)\s*', '', t_lower).strip()
    if clean_exact in league_data:
        rk = league_data[clean_exact].get("net_epa_rank") or league_data[clean_exact].get("rank")
        if rk and str(rk) not in ["-", ""]:
            return format_badge(rk), int(rk)

    for key, metrics in league_data.items():
        k_lower = key.lower().strip()
        match_found = False
        
        # --- 2. CLEAN THE DICTIONARY KEY THE EXACT SAME WAY ---
        k_lower = re.sub(r'\bst\.?\b', 'state', k_lower)
        
        if k_lower in ["unc", "n carolina", "n. carolina"]:
            k_lower = "north carolina"
        elif k_lower == "ku":
            k_lower = "kansas"

        # 1. Exact Match or Mascot Match
        if k_lower == t_lower or (len(mascot) > 3 and k_lower == mascot):
            match_found = True
            
        # 2. Substring match with strict anti-greedy safeguards
        elif k_lower in t_lower:
            # Must be a full word match (Prevents "duke" from matching "dukes")
            if re.search(rf'\b{re.escape(k_lower)}\b', t_lower):
                match_found = True
                # Prevent base schools (Illinois) from matching regional schools (Eastern Illinois)
                for mod in modifiers:
                    if re.search(rf'\b{re.escape(mod)}\b', t_lower) and not re.search(rf'\b{re.escape(mod)}\b', k_lower):
                        match_found = False
                        break
                        
        # 3. Reverse substring match
        elif t_lower in k_lower:
            if re.search(rf'\b{re.escape(t_lower)}\b', k_lower):
                match_found = True
                for mod in modifiers:
                    if re.search(rf'\b{re.escape(mod)}\b', k_lower) and not re.search(rf'\b{re.escape(mod)}\b', t_lower):
                        match_found = False
                        break

        if match_found:
            rk = metrics.get("net_epa_rank") or metrics.get("rank")
            if rk and str(rk) not in ["-", ""]:
                return format_badge(rk), int(rk)
                
    return "", 999

##Dynamic HTML Block

# ---------------------------------------------------------
# HELPER: RENDER CALENDAR SECTION
# ---------------------------------------------------------
def render_calendar_table(games_list, show_league_badge=True, global_stats=None):
    if not games_list:
        return "<div style='color: #a0aec0; font-size: 12px; padding: 10px 0;'>No games scheduled.</div>"
    
    if global_stats is None:
        global_stats = {}

    games_list.sort(key=lambda x: x['game_datetime'])
    chtml = "<table style='width: 100%; font-size: 12px; border-collapse: collapse; margin-top: 5px;'>"
    
    current_date_header = None
    for g in games_list:
        if g['date_header_str'] != current_date_header:
            current_date_header = g['date_header_str']
            chtml += f'<tr style="background-color: #f1f5f9;"><td colspan="3" style="padding: 6px 10px; font-weight: 700; color: #475569; font-size: 11px; text-transform: uppercase; border-bottom: 1px solid #e2e8f0; border-radius: 4px;">📅 {current_date_header}</td></tr>'

        tv_station = f" <span style='background: #fee2e2; color: #991b1b; padding: 2px 6px; border-radius: 4px; font-size: 10px; font-weight: 700;'>📺 {g['network']}</span>" if g['network'] else ""
        
        matchup_text = g['matchup']
        is_marquee = False
        
        # --- FIX: Use exact full names to prevent College/Pro mascot collisions ---
        is_my_team = False
        my_squads = [
            "76ers", 
            "philadelphia eagles", 
            "tottenham", 
            "delaware blue hens", 
            "ucla", 
            "phillies", 
            "philadelphia flyers"
        ]
        if any(squad in matchup_text.lower() for squad in my_squads):
            is_my_team = True
            
        league_key = g['league'].upper()

        # --- RANK INJECTION & MARQUEE CHECK ---
        if league_key in ["NFL", "EPL", "NHL", "NBA", "NCAAB", "NCAAF"] and ' vs. ' in matchup_text:
            try:
                away_raw, home_raw = matchup_text.split(' vs. ')
                
                # Fetch Analytics rank and format it as the primary traditional rank: (2)
                badge_format = "<span style='color: #0284c7; font-weight: 800; font-size: 10px;'>({rk})</span> "
                away_badge, away_val = get_league_badge_and_val(away_raw, league_key, global_stats, fmt=badge_format, style="")
                home_badge, home_val = get_league_badge_and_val(home_raw, league_key, global_stats, fmt=badge_format, style="")
                
                # Regex to flip the AP rank to [AP 1] and insert KenPom/EPA as (2)

                def format_ranks(raw_team, analytics_badge):
                    match = re.match(r'^\((\d+)\)\s*(.*)', raw_team)
                    if match:
                        ap_rk = match.group(1)
                        team_nm = match.group(2)
                        return f"<span style='color: #94a3b8; font-size: 10px;'>[AP {ap_rk}]</span> {analytics_badge}{team_nm}"
                    return f"{analytics_badge}{raw_team}"
                
                away_formatted = format_ranks(away_raw, away_badge)
                home_formatted = format_ranks(home_raw, home_badge)
                
                if league_key == "NCAAB":
                    sep = basketball_analytics.get_ncaab_matchup_sep(away_raw, home_raw)
                elif league_key == "EPL" or (league_key == "NCAAF" and g['game_datetime'].month in (12, 1)):
                    sep = "vs."
                else:
                    sep = "@"

                matchup_text = f"{away_formatted} {sep} {home_formatted}"
                
                # Marquee thresholds: Top 10 for Pro, Top 25 for College
                if league_key in ["NFL", "NHL", "NBA", "EPL"] and away_val <= 10 and home_val <= 10:
                    is_marquee = True
                elif league_key in ["NCAAB", "NCAAF"]:
                    # Highlight if BOTH teams are Top 25 in Analytics OR Top 25 in the AP Poll
                    if (away_val <= 25 and home_val <= 25) or (away_raw.startswith("(") and home_raw.startswith("(")):
                        is_marquee = True

            except Exception as e:
                print(f"⚠️ Error formatting {league_key} ranks in schedule: {e}")
    
        # Append home spread badge (e.g., "-4.5" or "+3.5") if available
        raw_spread = str(g.get('home_spread', '-')).strip()
        spread_badge = ""
        if raw_spread and raw_spread not in ["-", "None", ""]:
            disp_spread = "PK" if raw_spread in ["0", "0.0", "+0", "+0.0", "-0.0"] else raw_spread
            spread_badge = f" <span style='color: #0f172a; background-color: #e2e8f0; padding: 1px 6px; border-radius: 4px; font-size: 11px; font-weight: 800; margin-left: 4px;'>{disp_spread}</span>"

        # Live score handling
        if g['real_status'] in ['completed', 'in_progress'] and g['live_feed']:
            matchup_display = f"<span style='color: #dc2626; font-weight: bold;'>{g['live_feed']}</span>"
        else:
            matchup_display = f"{matchup_text}{spread_badge}{tv_station}"
            
        league_badge = f"<td style='padding: 8px 10px; color: #2563eb; font-weight: 700; width: 12%;'>[{g['league']}]</td>" if show_league_badge else ""
        
        # --- FIX: Prioritize "My Teams" highlight over standard Marquee games ---
        if is_my_team:
            row_bg = "#eff6ff"  # Soft blue background
            text_style = "color: #1e3a8a; font-weight: 900;" # Deep blue bold text
        elif is_marquee:
            row_bg = "#fffbeb"  # Soft yellow background
            text_style = "color: #0f172a; font-weight: 800;"
        else:
            row_bg = "transparent"
            text_style = "color: #1e293b;"
        
        chtml += f"<tr style='border-bottom: 1px solid #f1f5f9; background-color: {row_bg};'><td style='padding: 8px 10px; color: #475569; font-weight: 700; width: 22%;'>{g['time']}</td>{league_badge}<td style='padding: 8px 10px; {text_style}'>{matchup_display}</td></tr>"
        
    chtml += "</table>"
    return chtml

def check_and_clear_scheduled_cache(cache_file="raw_odds_cache.json"):
    """Deletes raw odds cache if running during scheduled morning/evening update windows."""
    now = datetime.datetime.now(ZoneInfo("America/New_York"))
    current_time = (now.hour, now.minute)
    
    # Target windows: ~7:00 AM (06:55 - 07:05) and ~5:52 PM (17:48 - 17:55)
    in_morning_window = (6, 55) <= current_time <= (7, 5)
    in_evening_window = (17, 48) <= current_time <= (17, 55)
    
    if (in_morning_window or in_evening_window) and os.path.exists(cache_file):
        try:
            os.remove(cache_file)
            print("🧹 [CACHE] Scheduled run window detected: Cleared raw_odds_cache.json")
        except Exception as e:
            print(f"⚠️ Could not remove cache file: {e}")

def fetch_espn_records(league):
    """Pulls SU records. Uses multiple endpoints to catch off-days and unranked CFB teams."""

    records_map = {}
    sport_path = ESPN_SPORT_MAP.get(league.lower())
    if not sport_path: return records_map
    
    urls = []
    base_url = f"https://site.api.espn.com/apis/site/v2/sports/{sport_path}/scoreboard"
    now = datetime.datetime.now()
    
    if league.upper() == "NCAAF":
        urls.append(base_url + "?groups=80&limit=150") # All FBS Teams
        urls.append(base_url + "?groups=81&limit=150") # All FCS Teams (Delaware)
    elif league.upper() == "NFL":
        urls.append(base_url)
    elif league.upper() == "MLB":
        # Fetch yesterday (Game 162) and tomorrow to guarantee we catch the teams regardless of off-days
        urls.append(base_url + f"?dates={(now - datetime.timedelta(days=1)).strftime('%Y%m%d')}")
        urls.append(base_url + f"?dates={(now + datetime.timedelta(days=1)).strftime('%Y%m%d')}")
    else:
        # NBA, NHL, EPL - Check today and tomorrow
        urls.append(base_url + f"?dates={now.strftime('%Y%m%d')}")
        urls.append(base_url + f"?dates={(now + datetime.timedelta(days=1)).strftime('%Y%m%d')}")

    for url in urls:
        try:
            res = requests.get(url, timeout=5)
            if res.status_code == 200:
                for event in res.json().get('events', []):
                    for comp in event['competitions'][0]['competitors']:
                        team_name = comp['team']['displayName'].lower()
                        
                        # Skip if we already found this team in a previous URL pass
                        if team_name in records_map: continue
                        
                        su_record = ""
                        records_list = comp.get('records', [])
                        if records_list:
                            rec_obj = next((r for r in records_list if r.get('type') == 'total' or r.get('name') == 'overall'), records_list[0])
                            su_record = rec_obj.get('summary', '')
                                
                        if league.upper() in ["EPL", "NHL"] and su_record:
                            parts = su_record.split('-')
                            if len(parts) >= 3:
                                pts = (int(parts[0]) * 3) + int(parts[1]) if league.upper() == "EPL" else (int(parts[0]) * 2) + int(parts[2])
                                records_map[team_name] = f"{su_record}, {pts} pts"
                        elif su_record:
                            records_map[team_name] = su_record
        except Exception:
            continue
            
    print(f"📊 [SU DATA] {league}: Found {len(records_map)} ESPN records")
    return records_map

def fetch_ats_records(league):
    """Pulls ATS / Run Line records seamlessly via pandas with a masked User-Agent."""
    
    records = {}
    url_map = {
        "NFL": "https://www.teamrankings.com/nfl/trends/ats_trends/",
        "NCAAF": "https://www.teamrankings.com/ncf/trends/ats_trends/",
        "NBA": "https://www.teamrankings.com/nba/trends/ats_trends/",
        "NCAAB": "https://www.teamrankings.com/ncb/trends/ats_trends/",
        "MLB": "https://www.teamrankings.com/mlb/trends/ats_trends/"
    }
    
    url = url_map.get(league.upper())
    if not url: return records
    
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/115.0.0.0 Safari/537.36"}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            df = pd.read_html(io.StringIO(res.text))[0]
            
            # Dynamically select the record column based on the sport's labeling
            if 'ATS Record' in df.columns:
                record_col = 'ATS Record'
            elif 'Run Line Record' in df.columns:
                record_col = 'Run Line Record'
            else:
                record_col = df.columns[1] # Default fallback to the second column
            
            for _, row in df.iterrows():
                team = str(row[df.columns[0]]).lower()
                ats = str(row[record_col])
                records[team] = f"{ats} ATS"
    except Exception as e:
        pass
        
    return records


# ---------------------------------------------------------
# MASTER DYNAMIC BUILDER (Returns Web HTML and Email HTML)
# ---------------------------------------------------------
def build_sports_briefings():
    t = log_step("START: Fetching NFL & NCAAF advanced metrics...")
    print("🏈 Fetching NFL & NCAAF advanced metrics...")
    football_stats = {
        "NFL": football_news.fetch_all_league_stats("NFL"),
        "NCAAF": football_news.fetch_all_league_stats("NCAAF")
    }
    log_step("DONE: NFL & NCAAF metrics", t)

    t = log_step("START: Fetching NHL metrics...")

    nhl_official = hockey_analytics.fetch_official_nhl_stats() if "NHL" in [k.upper() for k in LEAGUE_MAPPING.keys()] else {}
    nhl_advanced = hockey_analytics.fetch_moneypuck_stats() if "NHL" in [k.upper() for k in LEAGUE_MAPPING.keys()] else {}

    # --- NEW: Fetch NHL Power Rankings & EPL xPTS ---
    nhl_power_ranks = hockey_analytics.fetch_nhl_power_rankings() if "NHL" in [k.upper() for k in LEAGUE_MAPPING.keys()] else {}
    log_step("DONE: NHL metrics", t)

    t = log_step("START: Fetching EPL metrics...")

    epl_xpts_ranks = fetch_epl_xpts_rankings() if "EPL" in [k.upper() for k in LEAGUE_MAPPING.keys()] else {}

    log_step("DONE: EPL metrics", t)

    t = log_step("START: Fetching NBA & NCAAB KenPom metrics...")
    print("🏀 Fetching NBA & NCAAB KenPom-style metrics...")
    nba_stats = basketball_analytics.fetch_all_basketball_stats("NBA")
    ncaab_stats = basketball_analytics.fetch_all_basketball_stats("NCAAB")
    log_step("DONE: NBA & NCAAB metrics", t)

        # Unified stats dictionary accessible across all schedule renderers
    global_stats = {
        "NFL": football_stats.get("NFL", {}),
        "NCAAF": football_stats.get("NCAAF", {}),
        "NHL": nhl_power_ranks,
        "EPL": epl_xpts_ranks,
        "NBA": nba_stats,
        "NCAAB": ncaab_stats
    }

    eastern_tz = ZoneInfo("America/New_York")
    now_eastern = datetime.datetime.now(eastern_tz)
    today_date = get_sports_date(now_eastern)
    future_limit = now_eastern + datetime.timedelta(days=7)
    
    league_slates = {} 
    cache_file = r"C:\Users\jblum\Python\SportsNewsletter\raw_odds_cache.json"
    cached_raw_odds = {}
    cache_is_fresh = False

    # 1. Wipe cache during 7:00 AM / 5:52 PM windows, OR if '--refresh' is passed in terminal

    if "--refresh" in sys.argv and os.path.exists(cache_file):
        os.remove(cache_file)
        print("🔄 [MANUAL REFRESH] '--refresh' flag detected: Cleared raw_odds_cache.json")
    else:
        check_and_clear_scheduled_cache(cache_file)

    # 2. Load the cache if it exists, is < 15 hours old, AND has at least one active game across all leagues
    if os.path.exists(cache_file):
        try:
            file_age_hours = (time.time() - os.path.getmtime(cache_file)) / 3600
            if file_age_hours < 15:
                with open(cache_file, 'r') as f:
                    cached_raw_odds = json.load(f)
                # Ensure the cache isn't a dead/all-empty dictionary from a failed run
                if any(cached_raw_odds.values()):
                    cache_is_fresh = True
                    print(f"📦 [CACHE] Cache file loaded successfully (Age: {file_age_hours:.1f} hrs).")
                else:
                    print("⚠️ [CACHE] Cache file was completely empty. Forcing live fetch...")
        except Exception as e:
            print(f"Cache Read Error: {e}")
    
    for league, api_key in LEAGUE_MAPPING.items():
        t_lg = log_step(f"START {league}: Odds, Covers Injuries & Game News...")
        if cache_is_fresh and league in cached_raw_odds:
            raw_odds = cached_raw_odds[league]
            print(f"📦 [CACHE] Using cached odds for {league}.")
        else:
            print(f"🌐 [LIVE] Fetching fresh odds for {league}...")
            raw_odds = fetch_live_odds_clean(api_key)
            if raw_odds is not None:
                cached_raw_odds[league] = raw_odds
            else:
                raw_odds = []

        # 1. Early Exit: If no odds exist for this sport, skip all scraping!
        if not raw_odds:
            print(f"⏭️ [SKIP] No active odds for {league}. Skipping scrapers.")
            league_slates[league] = []
            continue

        # 2. Pre-filter College Games (remember to pass global_stats!)
        if league.upper() in ["NCAAF", "NCAAB"]:
            raw_odds = filter_college_games(raw_odds, league, global_stats)

        if not raw_odds:
            print(f"⏭️ [SKIP] No {league} games matched filter criteria.")
            league_slates[league] = []
            continue

        # 3. Only now fetch supporting league data
        covers_data = fetch_covers_consensus(league)
        tv_data = fetch_tv_networks(league)
        su_data = fetch_espn_records(league)
        ats_data = fetch_ats_records(league)
        
        parsed_games = parse_game_metrics(raw_odds, covers_data, tv_data, su_data, ats_data, league, global_stats)
            
        final_display_list = []
        for g in parsed_games:
            game_time = g.get('game_datetime') 
            # Ensure the game is strictly between TODAY and 7 days from now
            if game_time and today_date <= game_time.date() <= future_limit.date():
                final_display_list.append(g)
        
        if league.upper() not in ["NFL", "NCAAB", "NCAAF", "EPL", "MLB", "NHL", "NBA"]:
            final_display_list = final_display_list[:5]
            
        league_slates[league] = final_display_list
        log_step(f"DONE {league} ({len(final_display_list)} games)", t_lg)

    try:
        with open(cache_file, 'w') as f:
            json.dump(cached_raw_odds, f)
    except Exception as e:
        print(f"Cache Write Error: {e}")

    # ---------------------------------------------------------
    # 1. NEWS CONTENT (Used in Web & Email)
    # ---------------------------------------------------------
    FAVORITE_TEAMS = {
        "Philadelphia Eagles": 'Philadelphia Eagles News',
        "UCLA Bruins Men's Basketball": "UCLA Bruins Men's Basketball News",
        "Tottenham Hotspur": 'Tottenham Hotspur News',
        "Delaware Blue Hens": 'Delaware Blue Hens Football News',
   "Philadelphia 76ers": 'Philadelphia 76ers News'
    }
    t_news = log_step("START: Fetching Favorite Teams News...")
    news_card_content = ""
    for team_name, search_query in FAVORITE_TEAMS.items():
        articles = fetch_team_news(search_query) 
        encoded_fallback = urllib.parse.quote(search_query)
        google_search_url = f"https://www.google.com/search?q={encoded_fallback}&tbm=nws"
        
        news_card_content += f"<h4 style='margin: 12px 0 6px 0; color: #1e293b; font-size: 14px;'>{team_name}</h4>"
        if articles:
            news_card_content += "<ul style='margin: 0; padding-left: 20px; font-size: 12px; color: #334155;'>"
            for art in articles:
                display_title = art['title'][:80] + '...' if len(art['title']) > 80 else art['title']
                news_card_content += f"<li style='margin-bottom: 5px;'><a href='{art['link']}' target='_blank' style='color: #2563eb; text-decoration: none;'>{display_title}</a></li>"
            news_card_content += "</ul>"
        else:
            news_card_content += f"<div style='color: #94a3b8; font-size: 12px; padding-left: 5px; font-style: italic;'>No relevant new articles found from the last 72 hours.</div>"
        news_card_content += f"<div style='margin-top: 4px; margin-bottom: 10px; font-size: 11px; padding-left: 5px;'><a href='{google_search_url}' target='_blank' style='color: #64748b;'>↳ Search all news</a></div>"

    log_step("DONE: Fetching Favorite Teams News", t_news)

    # ---------------------------------------------------------
    # 2. COLLECT SCHEDULE DATA
    # ---------------------------------------------------------
    all_monitored_games = []
    t_sched = log_step("START: Fetching Live ESPN Scores & Today's Schedule...")
    for league, games in league_slates.items():
        for game in games:
            away_name = game['matchup'].split(' vs. ')[0]
            live_feed, real_status = get_live_espn_score(league, away_name)
            game_time = game.get('game_datetime', now_eastern)
            if real_status == 'completed' and now_eastern < game_time:
                real_status = 'upcoming'
                live_feed = None
                
            game['real_status'] = real_status 
            date_str = game.get('game_datetime', now_eastern).strftime("%A, %b %d")

            all_monitored_games.append({
                "league": league,
                "matchup": game['matchup'],
                "time": game.get('tv_info', 'TBD'),
                "network": game.get('network', ''),
                "game_datetime": game.get('game_datetime', now_eastern),
                "date_header_str": date_str,
                "real_status": real_status,
                "live_feed": live_feed,
                "home_spread": game.get('home_spread', '-')
            })

    # Filter Today's Games (Excluding NHL to reduce noise)
    today_games = [g for g in all_monitored_games if get_sports_date(g['game_datetime']) == today_date and g['league'].upper() != "NHL"]
    today_table_html = render_calendar_table(today_games, show_league_badge=True, global_stats=global_stats)
    log_step("DONE: Fetching Live ESPN Scores & Today's Schedule", t_sched)

    # ---------------------------------------------------------
    # 3. BUILD LEAGUE TABS (Schedule + Matchup Cards)
    # ---------------------------------------------------------

    def render_game_block(game, league):
        block_html = (
            "<div style='background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; "
            "padding: 20px; margin-bottom: 20px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05);'>"
        )
        away_team, home_team = game['matchup'].split(' vs. ')

        # Inject overall rankings into the card header for Pro & College
        if league.upper() in ["NFL", "EPL", "NHL", "NBA", "NCAAB", "NCAAF"]:
            badge_format = "<span style='color: #0284c7; font-weight: 800; font-size: 14px;'>({rk})</span> "
            away_rk_str, _ = get_league_badge_and_val(away_team, league, global_stats, fmt=badge_format, style="")
            home_rk_str, _ = get_league_badge_and_val(home_team, league, global_stats, fmt=badge_format, style="")
            

            def format_card_ranks(raw_team, analytics_badge):
                match = re.match(r'^\((\d+)\)\s*(.*)', raw_team)
                if match:
                    ap_rk = match.group(1)
                    team_nm = match.group(2)
                    return f"<span style='color: #94a3b8; font-size: 14px;'>[AP {ap_rk}]</span> {analytics_badge}{team_nm}"
                return f"{analytics_badge}{raw_team}"
                
            main_title = f"{league}: {format_card_ranks(away_team, away_rk_str)} vs. {format_card_ranks(home_team, home_rk_str)}"
        else:
            main_title = f"{league}: {game['matchup']}"

        # Clean AP poll ranking prefixes like "(1) " so scrapers match cleanly
        clean_away = away_team.split(') ', 1)[1] if (away_team.startswith('(') and ') ' in away_team) else away_team
        clean_home = home_team.split(') ', 1)[1] if (home_team.startswith('(') and ') ' in home_team) else home_team

        # --- DATA FETCHING (LEAGUE-SPECIFIC) ---
        if league.upper() == "EPL":
            away_last_5_data = fetch_epl_xg_form(away_team)
            home_last_5_data = fetch_epl_xg_form(home_team)
            h2h_data = fetch_epl_head_to_head(away_team, home_team)
            away_metrics = fetch_epl_team_metrics(away_team)
            home_metrics = fetch_epl_team_metrics(home_team)
            away_last_5_html = build_xg_form_html(away_team, away_last_5_data, away_metrics)
            home_last_5_html = build_xg_form_html(home_team, home_last_5_data, home_metrics)
            h2h_html = build_h2h_html(h2h_data)
            away_injuries = fetch_epl_injuries(away_team)
            home_injuries = fetch_epl_injuries(home_team)
        else:
            away_last_5_data = fetch_last_5_games(away_team, league)
            home_last_5_data = fetch_last_5_games(home_team, league)
            away_last_5_html = build_last_5_html(away_team, away_last_5_data)
            home_last_5_html = build_last_5_html(home_team, home_last_5_data)
            h2h_html = ""
            away_injuries = ""
            home_injuries = ""

        # --- ADVANCED STATS (NFL, NCAAF, NHL) ---
        matchup_stats_html = ""
        if league.upper() in ["NFL", "NCAAF"]:
            global_data = football_stats.get(league.upper(), {})
            matchup_stats_html = football_news.build_matchup_stats_html(clean_away, clean_home, league, global_data)
        elif league.upper() == "NHL":
            matchup_stats_html = hockey_analytics.build_nhl_matchup_html(clean_away, clean_home, nhl_official, nhl_advanced)
        elif league.upper() in ["NBA", "NCAAB"]:
            matchup_stats_html = basketball_analytics.build_basketball_matchup_html(clean_away, clean_home, league, global_stats.get(league.upper(), {}))
                

        # --- CARD HEADER (TITLE + BROADCAST INFO) ---
        block_html += (
            f"<div style='display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px;'>"
            f"<h4 style='margin: 0; font-size: 16px; color: #1e293b; font-weight: 700; width: 65%;'>{main_title}</h4>"
            f"<div style='text-align: right; min-width: 120px;'>"
            f"<span style='background: #f1f5f9; color: #475569; font-size: 11px; padding: 4px 8px; border-radius: 6px; font-weight: 700;'>"
            f"{game.get('game_date', '')} • {game['tv_info']}</span>"
        )
        if game.get('network'):
            block_html += f"<br><span style='color: #dc2626; font-size: 11px; font-weight: 800; display: inline-block; margin-top: 4px;'>📺 {game.get('network')}</span>"
        block_html += "</div></div>"

        # --- CLEAN UP THE ODDS STRING ---
        display_odds = game['odds']
        if "[FanDuel]" in display_odds and "|" in display_odds:
            try:
                raw_odds = display_odds.replace("[FanDuel] ", "")
                away_side, home_side = raw_odds.split(" | ")
                
                # Strip vig/juice (e.g., -114)
                away_side = away_side.split(" (")[0]
                home_side = home_side.split(" (")[0]
                
                # Format positive spreads with '+'
                away_odds_name, away_spread = away_side.rsplit(" ", 1)
                if float(away_spread) > 0 and not away_spread.startswith("+"):
                    away_spread = f"+{away_spread}"
                    
                home_odds_name, home_spread = home_side.rsplit(" ", 1)
                if float(home_spread) > 0 and not home_spread.startswith("+"):
                    home_spread = f"+{home_spread}"
                    
                display_odds = f"{away_odds_name} {away_spread} | {home_odds_name} {home_spread}"
            except Exception:
                pass  # Fall back to original odds text if parsing encounters unusual formatting

        # --- ODDS & CONSENSUS TABLE ---
        if league.upper() == "EPL":
            # Classic layout for Soccer's 3-way Moneyline
            block_html += (
                f"<table style='width: 100%; font-size: 13px; border-collapse: collapse;'>"
                f"<tr><td style='padding: 6px 0; color: #64748b; width: 28%;'>FanDuel Lines:</td>"
                f"<td style='font-weight: 700; color: #0f172a;'>{display_odds}</td></tr>"
            )
        else:
            # Extract spread values from display_odds if individual keys aren't in game yet
            away_sp = game.get('away_spread')
            home_sp = game.get('home_spread')
            if not away_sp and "|" in display_odds:
                try:
                    parts = display_odds.split(" | ")
                    away_sp = parts[0].rsplit(" ", 1)[-1]
                    home_sp = parts[1].rsplit(" ", 1)[-1]
                except Exception:
                    away_sp, home_sp = "-", "-"

            away_ml = game.get('away_ml', '-')
            home_ml = game.get('home_ml', '-')
            total_val = game.get('total', '-')

            block_html += (
                f"<table style='width: 100%; font-size: 12px; border-collapse: collapse; margin-bottom: 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; text-align: center;'>"
                f"    <thead>"
                f"        <tr style='background: #edf2f7; color: #64748b; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px;'>"
                f"            <th style='padding: 6px 10px; text-align: left;'>Team</th>"
                f"            <th style='padding: 6px;'>Spread</th>"
                f"            <th style='padding: 6px;'>Moneyline</th>"
                f"            <th style='padding: 6px;'>Total</th>"
                f"        </tr>"
                f"    </thead>"
                f"    <tbody>"
                f"        <tr style='border-bottom: 1px solid #e2e8f0;'>"
                f"            <td style='padding: 6px 10px; text-align: left; font-weight: 600;'>{away_team} <span style='font-size: 10px; color: #64748b; font-weight: normal;'>{game.get('away_record', '')}</span></td>"
                f"            <td style='padding: 6px; font-weight: 700; color: #0f172a;'>{away_sp or '-'}</td>"
                f"            <td style='padding: 6px; font-weight: 700; color: #2563eb;'>{away_ml}</td>"
                f"            <td style='padding: 6px; font-weight: 700; color: #0f172a;'>{'O ' + str(total_val) if total_val != '-' else '-'}</td>"
                f"        </tr>"
                f"        <tr>"
                f"            <td style='padding: 6px 10px; text-align: left; font-weight: 600;'>{home_team} <span style='font-size: 10px; color: #64748b; font-weight: normal;'>{game.get('home_record', '')}</span></td>"
                f"            <td style='padding: 6px; font-weight: 700; color: #0f172a;'>{home_sp or '-'}</td>"
                f"            <td style='padding: 6px; font-weight: 700; color: #2563eb;'>{home_ml}</td>"
                f"            <td style='padding: 6px; font-weight: 700; color: #0f172a;'>{'U ' + str(total_val) if total_val != '-' else '-'}</td>"
                f"        </tr>"
                f"    </tbody>"
                f"</table>"
                f"<table style='width: 100%; font-size: 13px; border-collapse: collapse;'>"
            )
        
        if "MLB" in league.upper():
            block_html += f"<tr><td style='padding: 6px 0; color: #64748b; width: 28%;'>Probable Pitchers:</td><td style='color: #2563eb; font-weight: 700;'>⚾ {game.get('pitchers', 'TBD vs TBD')}</td></tr>"
        if league.upper() != "EPL":
            block_html += f"<tr><td style='padding: 6px 0; color: #64748b; width: 28%;'>Covers Consensus:</td><td>{format_consensus(game.get('covers', {}))}</td></tr>"
            
        block_html += f"<tr><td style='padding: 6px 0; color: #64748b; font-weight: 700; vertical-align: top; width: 28%;'>Global News:</td><td>{game.get('news_html', '')}</td></tr></table>"

        # --- INJURIES (NON-EPL COLLAPSIBLE) ---
        injury_content = game.get('injury_html', '')
        if league.upper() != "EPL" and injury_content and injury_content.strip():
            block_html += (
                f"<details style='margin: 12px 0;'>"
                f"<summary style='cursor: pointer; font-size: 12px; font-weight: 700; color: #dc2626; background: #fef2f2; padding: 8px 12px; border-radius: 6px; border: 1px solid #fca5a5;'>"
                f"🏥 View {away_team} & {home_team} Injury Report</summary>"
                f"<div style='margin-top: 8px;'>{injury_content}</div>"
                f"</details>"
            )

        # --- ADVANCED STATS TABLE (EPA / PPG / YPG) ---
        block_html += matchup_stats_html

        # --- FORM / LAST 5 GAMES LOGS ---
        if league.upper() == "EPL":
            if away_injuries or home_injuries:
                block_html += (
                    f"<details style='margin-bottom: 15px;'>"
                    f"<summary style='cursor: pointer; font-size: 13px; font-weight: 700; color: #dc2626; background: #fef2f2; padding: 8px 12px; border-radius: 6px; border: 1px solid #fca5a5;'>"
                    f"🏥 View {away_team} & {home_team} Injuries</summary>"
                    f"<div style='margin-top: 10px;'>{away_injuries}{home_injuries}</div>"
                    f"</details>"
                )
            block_html += away_last_5_html + home_last_5_html
        else:
            block_html += away_last_5_html
            if "MLB" in league.upper() and game.get('away_pitcher_logs'):
                block_html += game['away_pitcher_logs']
            block_html += home_last_5_html
            if "MLB" in league.upper() and game.get('home_pitcher_logs'):
                block_html += game['home_pitcher_logs']
            
        block_html += h2h_html

        # --- FANDUEL DIRECT ACTION BUTTON ---
        fd_url = (
            "https://sportsbook.fanduel.com/soccer/english-premier-league"
            if league.upper() == "EPL"
            else f"https://sportsbook.fanduel.com/navigation/{league.lower()}"
        )
        block_html += (
            f"<a href='{fd_url}' target='_blank' style='display: block; background-color: #0284c7; "
            f"color: white; text-align: center; padding: 10px; text-decoration: none; border-radius: 8px; "
            f"font-weight: 700; font-size: 13px; margin-top: 15px;'>Open {league} Market on FanDuel App 📲</a>"
            f"</div>"
        )
        return block_html
    
    t_cards = log_step("START: Rendering League Tabs & Scraping Covers Last 5...")
    boards_html = ""
    dynamic_nav_buttons = ""
    
    for league, games in league_slates.items():
        if not games: continue
        
        l_id = league.lower()
        dynamic_nav_buttons += f"<button class='tab-btn' id='btn-{l_id}' onclick=\"switchTab('{l_id}')\">🏆 {league}</button>"
        boards_html += f"<div id='tab-{l_id}' class='tab-content'>"

        if league.upper() == "NCAAB":
            fm_top5 = basketball_analytics.fetch_kenpom_fanmatch(top_n=5)
            boards_html += build_fanmatch_table_html(fm_top5) 

        
# 1. League-Specific Schedule Table at Top (1-Day vs 7-Day filter)
        if league.upper() == "MLB":
            league_schedule_games = baseball_news.fetch_mlb_7_day_schedule()
            days_label = "7 Days"
        elif league.upper() in ["NHL","NBA", "NCAAB"]:
            # Restrict NHL and NBA to today's date only
            league_schedule_games = [
                g for g in all_monitored_games 
                if g['league'].upper() == league.upper() and get_sports_date(g['game_datetime']) == today_date
            ]
            days_label = "Today"
        else:
            league_schedule_games = [g for g in all_monitored_games if g['league'].upper() == league.upper()]
            days_label = "7 Days"   

        # 1. League-Specific Schedule Table at Top (1-Day vs 7-Day filter)
        # ... (keep the if/else logic determining league_schedule_games)
        
        # --- NEW: NFL gets the nfelo link, other leagues stay standard ---
        # Dynamic attribution links per league
        league_links = {
            "NFL": ("https://www.nfeloapp.com/nfl-power-ratings/", "Ratings by nfelo ↗"),
            "EPL": ("https://understat.com/league/EPL", "xPTS by Understat ↗"),
            "NHL": ("https://moneypuck.com/power.htm", "Rankings by MoneyPuck ↗"),
            "NBA": ("https://www.basketball-reference.com/leagues/NBA_2027.html", "Four Factors via B-Ref ↗"),
            "NCAAB": ("https://kenpom.com/", "Ratings & Scouting Report by KenPom ↗")
        }
        link_url, link_text = league_links.get(league.upper(), (None, None))
        
        boards_html += f"<div class='card-container'>"
        boards_html += f"<div style='display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px;'>"
        boards_html += f"  <h3 style='margin: 0; color: #1e293b; font-size: 15px;'>📅 Upcoming {league} Schedule ({days_label})</h3>"
        if link_url:
            boards_html += f"  <a href='{link_url}' target='_blank' style='font-size: 12px; color: #2563eb; text-decoration: none; font-weight: 600;'>{link_text}</a>"
        boards_html += f"</div>"

        # Pass global_stats (which contains NFL, NHL, and EPL)
        boards_html += render_calendar_table(league_schedule_games, show_league_badge=False, global_stats=global_stats)
        boards_html += "</div>"
        
        # 2. Detailed Matchup Analysis Blocks
        upcoming_games = [g for g in games if g.get('real_status', 'upcoming') == 'upcoming']
        for game in upcoming_games:
            boards_html += render_game_block(game, league)
        boards_html += "</div>"
    log_step("DONE: Rendering League Tabs & Covers Last 5", t_cards)    


    # ---------------------------------------------------------
    # 4. FINAL WEB DASHBOARD HTML (With Modern CSS)
    # ---------------------------------------------------------
    web_dashboard_html = f"""<!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        
        <!-- iOS Standalone Web App Tags -->
        <meta name="apple-mobile-web-app-capable" content="yes">
        <meta name="mobile-web-app-capable" content="yes">
        <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
        <meta name="apple-mobile-web-app-title" content="Sports Slate">
        
        <!-- Retro Arcade Neon Custom iOS Home Screen Icon -->
        <link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png?v=5">
        <link rel="icon" type="image/png" sizes="180x180" href="apple-touch-icon.png?v=5">
        <link rel="manifest" href="manifest.json">
        <title>Sports NewsLetter</title>
        <style>
            body {{
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
                background-color: #f8fafc;
                color: #0f172a;
                margin: 0 auto;
                max-width: 960px;
                padding: 24px 16px;
            }}
            .tab-nav {{
                display: flex;
                gap: 8px;
                overflow-x: auto;
                padding-bottom: 8px;
                margin-bottom: 20px;
                white-space: nowrap;
            }}
            
            /* NEW: Allow buttons to wrap into neat rows on computer screens */
            @media (min-width: 768px) {{
                .tab-nav {{
                    flex-wrap: wrap;
                    white-space: normal;
                    overflow-x: visible;
                }}
            }}
            .tab-btn {{
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                padding: 10px 18px;
                border-radius: 9999px;
                cursor: pointer;
                font-weight: 600;
                color: #64748b;
                font-size: 13px;
                transition: all 0.2s ease;
                box-shadow: 0 1px 2px rgba(0,0,0,0.05);
            }}
            .tab-btn:hover {{
                background-color: #f1f5f9;
                color: #1e293b;
            }}
            .tab-btn.active {{
                background-color: #2563eb;
                color: #ffffff;
                border-color: #2563eb;
                box-shadow: 0 4px 6px -1px rgba(37, 99, 235, 0.2);
            }}
            .tab-content {{ display: none; }}
            .card-container {{
                background: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 12px;
                padding: 20px;
                margin-bottom: 20px;
                box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05);
            }}
            /* --- CUSTOM CSS TOOLTIPS FOR MOBILE & DESKTOP --- */
            .nhl-tooltip {{
                position: relative;
                display: inline-block;
                cursor: help;
                border-bottom: 1px dotted #94a3b8;
                outline: none;
                -webkit-tap-highlight-color: transparent;
            }}
            .nhl-tooltip .tooltip-text {{
                display: none;
                width: 230px;
                background-color: #1e293b;
                color: #ffffff;
                text-align: left;
                border-radius: 8px;
                padding: 12px 14px;
                position: absolute;
                z-index: 999;
                bottom: 130%;
                left: 50%;
                transform: translateX(-50%);
                font-size: 11px;
                font-weight: normal;
                line-height: 1.45;
                box-shadow: 0 10px 15px -3px rgba(0,0,0,0.3);
                white-space: normal;
                cursor: default;
            }}
            /* Downward pointing triangle */
            .nhl-tooltip .tooltip-text::after {{
                content: "";
                position: absolute;
                top: 100%;
                left: 50%;
                margin-left: -6px;
                border-width: 6px;
                border-style: solid;
                border-color: #1e293b transparent transparent transparent;
            }}
            /* Close "X" Button */
            .nhl-tooltip .tooltip-close {{
                position: absolute;
                top: 6px;
                right: 8px;
                font-size: 13px;
                font-weight: 700;
                color: #94a3b8;
                padding: 4px 6px;
                line-height: 1;
                cursor: pointer;
                -webkit-tap-highlight-color: transparent;
            }}
            .nhl-tooltip .tooltip-close:hover {{
                color: #ffffff;
            }}
            /* Desktop hover: active unless explicitly closed */
            @media (hover: hover) and (pointer: fine) {{
                .nhl-tooltip:hover:not(.is-closed) .tooltip-text {{
                    display: block;
                }}
            }}
            /* Mobile tap / active state */
            .nhl-tooltip.is-active .tooltip-text {{
                display: block;
            }}
        </style>
    </head>
    <body>
        <div style="text-align: right; font-size: 12px; color: #64748b; font-weight: 600; margin-bottom: 12px; letter-spacing: 0.5px;">
          Last Updated: {now_eastern.strftime('%B %d, %I:%M %p ET')}
        </div>
    
        <div class="tab-nav">
            <button class="tab-btn" id="btn-today" onclick="switchTab('today')">⚡ Today's Slate</button>
            <button class="tab-btn" id="btn-news" onclick="switchTab('news')">🦅 My Team News</button>
            {dynamic_nav_buttons}
            <button class="tab-btn" id="btn-dynasty" onclick="switchTab('dynasty')" style="display: none;">🏈 Dynasty Roster</button>
        </div>
        <!-- PULL-TO-REFRESH INDICATOR -->
        <div id="ptr-indicator" style="display: none; text-align: center; padding: 8px; font-size: 12px; font-weight: 700; color: #2563eb; background: #eff6ff; border-radius: 8px; margin-bottom: 12px;">
            🔄 Pull down to refresh...
        </div>

        <!-- INSTANT FILTER / SEARCH BAR -->
        <div style="display: flex; gap: 8px; margin-bottom: 16px; align-items: center;">
            <div style="position: relative; flex: 1;">
                <input type="text" id="slate-search" oninput="filterSlate()" placeholder="🔍 Filter teams or TV (e.g. Eagles, ESPN)..." 
                       style="width: 100%; box-sizing: border-box; padding: 10px 36px 10px 14px; border: 1px solid #cbd5e1; border-radius: 10px; font-size: 13px; background: #ffffff; color: #0f172a; outline: none; box-shadow: 0 1px 2px rgba(0,0,0,0.04);">
                <button id="clear-search-btn" onclick="clearSlateSearch()" style="display: none; position: absolute; right: 10px; top: 50%; transform: translateY(-50%); background: #e2e8f0; border: none; border-radius: 50%; width: 20px; height: 20px; font-size: 11px; font-weight: bold; color: #475569; cursor: pointer; line-height: 1;">✕</button>
            </div>
            <button onclick="forceRefreshApp()" title="Refresh Data" style="background: #ffffff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 10px 12px; font-size: 13px; font-weight: 700; color: #475569; cursor: pointer; box-shadow: 0 1px 2px rgba(0,0,0,0.04);">🔄</button>
        </div>
        
        <!-- TAB 1: TODAY'S GAMES ONLY -->
        <div id="tab-today" class="tab-content">
            <div class="card-container">
                <h3 style="margin-top: 0; color: #1e293b; font-size: 16px; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px;">⚡ Today's Live Schedule</h3>
                {today_table_html}
            </div>
        </div>

        <!-- TAB 2: NEWS -->
        <div id="tab-news" class="tab-content">
            <div class="card-container">
                <h3 style="margin-top: 0; color: #1e293b; font-size: 16px; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px;">📰 Favorite Teams Headlines</h3>
                {news_card_content}
            </div>
        </div>

        <!-- TAB 3: DYNASTY ROSTER (IFRAME) -->
        <div id="tab-dynasty" class="tab-content">
            <div class="card-container" style="padding: 0; overflow: hidden;">
                <iframe src="fantasy.html" style="width: 100%; height: 850px; border: none;"></iframe>
            </div>
        </div>

        <!-- DYNAMIC LEAGUE TABS -->
        {boards_html}

        <script>
            // Boss Mode Check
            const urlParams = new URLSearchParams(window.location.search);
            if (urlParams.get('boss') === '1') {{
                const bossBtn = document.getElementById('btn-dynasty');
                if (bossBtn) bossBtn.style.display = 'inline-block';
            }}

            function switchTab(tabName) {{
                document.querySelectorAll('.tab-content').forEach(el => el.style.display = 'none');
                document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
                
                const target = document.getElementById('tab-' + tabName);
                const btn = document.getElementById('btn-' + tabName);
                
                if (target) target.style.display = 'block';
                if (btn) btn.classList.add('active');
                
                window.location.hash = tabName;
            }}

            // --- LIVE SEARCH / FILTER ---
            function filterSlate() {{
                const input = document.getElementById('slate-search');
                const clearBtn = document.getElementById('clear-search-btn');
                const query = input.value.toLowerCase().trim();
                clearBtn.style.display = query ? 'block' : 'none';

                // Find whichever tab is currently visible
                const activeTab = Array.from(document.querySelectorAll('.tab-content')).find(el => el.style.display === 'block');
                if (!activeTab) return;

                // 1. Filter schedule table rows (keep date headers visible if they have matching games)
                activeTab.querySelectorAll('.card-container table tr').forEach(row => {{
                    if (row.querySelector('td[colspan]')) return; // Skip date header rows
                    const text = row.innerText.toLowerCase();
                    row.style.display = (!query || text.includes(query)) ? '' : 'none';
                }});

                // 2. Filter matchup analysis cards by header (teams, league, date, TV) only — ignore Last 5 tables
                Array.from(activeTab.children).forEach(card => {{
                    if (card.classList.contains('card-container')) return; // Keep top schedule card
                    const headerDiv = card.firstElementChild;
                    const text = (headerDiv ? headerDiv.innerText : card.innerText).toLowerCase();
                    card.style.display = (!query || text.includes(query)) ? 'block' : 'none';
                }});

                // 3. Filter My Team News sections if on the News tab
                if (activeTab.id === 'tab-news') {{
                    activeTab.querySelectorAll('h4').forEach(h4 => {{
                        const ul = h4.nextElementSibling;
                        const moreLink = ul ? ul.nextElementSibling : null;
                        const match = !query || h4.innerText.toLowerCase().includes(query) || (ul && ul.innerText.toLowerCase().includes(query));
                        h4.style.display = match ? '' : 'none';
                        if (ul) ul.style.display = match ? '' : 'none';
                        if (moreLink) moreLink.style.display = match ? '' : 'none';
                    }});
                }}
            }}

            function clearSlateSearch() {{
                const input = document.getElementById('slate-search');
                input.value = '';
                filterSlate();
                input.focus();
            }}

            // --- CACHE-BUSTING REFRESH ---
            function forceRefreshApp() {{
                const ptr = document.getElementById('ptr-indicator');
                if (ptr) {{
                    ptr.style.display = 'block';
                    ptr.innerText = '⏳ Fetching latest slate...';
                }}
                const url = new URL(window.location.href);
                url.searchParams.set('t', Date.now());
                window.location.replace(url.toString());
            }}

            // --- iOS STANDALONE PULL-TO-REFRESH ---
            let ptrStartY = 0;
            let ptrTriggered = false;
            window.addEventListener('touchstart', (e) => {{
                if (window.scrollY <= 0) {{
                    ptrStartY = e.touches[0].clientY;
                    ptrTriggered = false;
                }}
            }}, {{ passive: true }});

            window.addEventListener('touchmove', (e) => {{
                if (ptrStartY > 0 && window.scrollY <= 0) {{
                    const pullDist = e.touches[0].clientY - ptrStartY;
                    const ptr = document.getElementById('ptr-indicator');
                    if (pullDist > 35 && ptr) {{
                        ptr.style.display = 'block';
                        if (pullDist > 85) {{
                            ptr.innerText = '🚀 Release to refresh slate!';
                            ptrTriggered = true;
                        }} else {{
                            ptr.innerText = '⬇️ Pull down to refresh...';
                            ptrTriggered = false;
                        }}
                    }}
                }}
            }}, {{ passive: true }});

            window.addEventListener('touchend', () => {{
                const ptr = document.getElementById('ptr-indicator');
                if (ptrTriggered) {{
                    forceRefreshApp();
                }} else if (ptr) {{
                    ptr.style.display = 'none';
                }}
                ptrStartY = 0;
            }});

            // --- NHL TOOLTIP HANDLERS ---
            function toggleTooltip(el, e) {{
                if (e.target.classList.contains('tooltip-close')) return;
                el.classList.remove('is-closed');
                el.classList.toggle('is-active');
            }}

            function closeTooltip(closeBtn, e) {{
                e.stopPropagation();
                const parent = closeBtn.closest('.nhl-tooltip');
                if (parent) {{
                    parent.classList.remove('is-active');
                    parent.classList.add('is-closed');
                    parent.blur();
                }}
            }}

            document.addEventListener('mouseover', (e) => {{
                if (!e.target.closest('.nhl-tooltip')) {{
                    document.querySelectorAll('.nhl-tooltip.is-closed').forEach(el => el.classList.remove('is-closed'));
                }}
            }});

            window.addEventListener('DOMContentLoaded', () => {{
                let currentHash = window.location.hash.replace('#', '');
                if (!currentHash || !document.getElementById('tab-' + currentHash)) {{
                    currentHash = 'today';
                }}
                switchTab(currentHash);
            }});
        </script>
        <script>
            // Force external links to open in Safari ONLY on iOS standalone Home Screen apps
            const isIOSDevice = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
            const isIOSStandalone = isIOSDevice && ((window.navigator.standalone === true) || window.matchMedia('(display-mode: standalone)').matches);
            if (isIOSStandalone) {{
                function routeLinksToSafari() {{
                    document.querySelectorAll('a[href^="http"]').forEach(link => {{
                        if (!link.href.includes('jblum4242-netizen.github.io')) {{
                            link.removeAttribute('target');
                            link.href = link.href.replace(/^http(s?):\\/\\//i, 'x-safari-http$1://');
                        }}
                    }});
                }}
                window.addEventListener('DOMContentLoaded', routeLinksToSafari);
                routeLinksToSafari();

                document.addEventListener('click', function(e) {{
                    const link = e.target.closest('a');
                    if (link && link.href && link.href.startsWith('http') && !link.href.includes('jblum4242-netizen.github.io')) {{
                        e.preventDefault();
                        window.location.href = link.href.replace(/^http(s?):\\/\\//i, 'x-safari-http$1://');
                    }}
                }});
            }}
        </script>
    </body>
    </html>"""   

    # ---------------------------------------------------------
    # 5. LIGHTWEIGHT EMAIL HTML
    # ---------------------------------------------------------
    email_html = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; color: #0f172a; padding: 10px;">
        <h2 style="color: #1e293b; margin-bottom: 4px;">🚀 Daily Sports Digest</h2>
        <div style="font-size: 12px; color: #64748b; margin-bottom: 16px;">{now_eastern.strftime("%A, %B %d, %Y")}</div>

        <!-- TODAY'S SCHEDULE -->
        <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; margin-bottom: 20px;">
            <h3 style="margin-top: 0; font-size: 15px; color: #1e293b; border-bottom: 2px solid #e2e8f0; padding-bottom: 6px;">📅 Today's Games</h3>
            {today_table_html}
        </div>

        <!-- SQUAD NEWS -->
        <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; margin-bottom: 20px;">
            <h3 style="margin-top: 0; font-size: 15px; color: #1e293b; border-bottom: 2px solid #e2e8f0; padding-bottom: 6px;">📰 Squads News</h3>
            {news_card_content}
        </div>

        <!-- CALL TO ACTION BUTTON -->
        <a href="https://jblum4242-netizen.github.io/SportsNewsletter/" target="_blank" style="display: block; background: #2563eb; color: #ffffff; text-align: center; padding: 14px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 14px;">
            Open Full Interactive Dashboard 📊
        </a>
    </div>
    """

    return web_dashboard_html, email_html


def push_to_github():
    """Pushes the updated index.html and fantasy.html to GitHub Pages automatically."""
    try:
        repo_dir = r"C:\Users\jblum\Python\SportsNewsletter"
        # The "." tells Git to add all updated files in the folder (including fantasy.html)
        subprocess.run(["git", "-C", repo_dir, "add", "."], check=True)
        subprocess.run(["git", "-C", repo_dir, "commit", "-m", "Daily dashboard & fantasy update"], check=True)
        subprocess.run(["git", "-C", repo_dir, "push"], check=True)
        print("🚀 [GITHUB] Dashboard pushed successfully to GitHub Pages.")
    except Exception as e:
        print(f"⚠️ [GITHUB] Could not push to GitHub: {e}")

def send_daily_email(html_content):
    """Sends the HTML content via email."""
    eastern_tz = ZoneInfo("America/New_York")
    now_eastern = datetime.datetime.now(eastern_tz)
    today_str = now_eastern.strftime("%B %d, %Y") 
    
    active_recipients = ["jblum4242@gmail.com"] 
    
    if now_eastern.hour >= 17:
        active_recipients.append("ruslana1111@gmail.com")
        
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"🚀 Today's Games : {today_str}"
    msg["From"] = SENDER_EMAIL
    msg['To'] = ", ".join(active_recipients)
    msg.attach(MIMEText(html_content, "html"))
    
    try:
        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        server.sendmail(SENDER_EMAIL, active_recipients, msg.as_string())
        print(f"💰 [SUCCESS] Report dispatched to: {', '.join(active_recipients)}")
        server.quit()
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == '__main__':
    _SCRIPT_START = time.time()
    t_main = log_step("START: Full SportsNewsletter Pipeline")

    # 1. Generate both web and email HTML versions
    web_html, email_html = build_sports_briefings()
    
    # 2. Save the full app to index.html for GitHub Pages
    file_path = r"C:\Users\jblum\Python\SportsNewsletter\index.html"
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(web_html)
    print("📝 [LOCAL] Successfully updated index.html.")
    
    # 3. Generate the Dynasty Roster (fantasy.html)
    t_fan = log_step("START: Generating Dynasty Roster (fantasy_news.py)...")
    try:
        subprocess.run(
            ["python", r"C:\Users\jblum\Python\SportsNewsletter\fantasy_news.py", *sys.argv[1:]],
            check=True
        )
    except Exception as e:
        print(f"⚠️ Could not generate fantasy.html: {e}")
    log_step("DONE: Dynasty Roster (fantasy_news.py)", t_fan)
    
    # 4. Automatically push the web app update to GitHub Pages
    t_git = log_step("START: Pushing to GitHub Pages...")
    push_to_github()
    log_step("DONE: GitHub Pages Push", t_git)
    
    # 5. Dispatch the lightweight digest via email
    t_mail = log_step("START: Sending daily email...")
    send_daily_email(email_html)
    log_step("DONE: Daily Email Sent", t_mail)

    log_step("🏁 ALL DONE: Pipeline Complete", t_main)