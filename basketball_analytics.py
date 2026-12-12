import datetime
import io
import json
import os
import re
import sys
from zoneinfo import ZoneInfo
import pandas as pd
import requests

# ==========================================
# CONFIGURATION & TEAM CROSSWALKS
# ==========================================
KENPOM_API_KEY = "b6804c0314dde34b6ab248a3b5ea7468ebea43e21972f401c5d3375b39adf44e"


NBA_MASCOT_MAP = {
    "hawks": "atlanta hawks", "celtics": "boston celtics", "nets": "brooklyn nets",
    "hornets": "charlotte hornets", "bulls": "chicago bulls", "cavaliers": "cleveland cavaliers",
    "mavericks": "dallas mavericks", "nuggets": "denver nuggets", "pistons": "detroit pistons",
    "warriors": "golden state warriors", "rockets": "houston rockets", "pacers": "indiana pacers",
    "clippers": "los angeles clippers", "lakers": "los angeles lakers", "grizzlies": "memphis grizzlies",
    "heat": "miami heat", "bucks": "milwaukee bucks", "timberwolves": "minnesota timberwolves",
    "pelicans": "new orleans pelicans", "knicks": "new york knicks", "thunder": "oklahoma city thunder",
    "magic": "orlando magic", "76ers": "philadelphia 76ers", "suns": "phoenix suns",
    "blazers": "portland trail blazers", "kings": "sacramento kings", "spurs": "san antonio spurs",
    "raptors": "toronto raptors", "jazz": "utah jazz", "wizards": "washington wizards"
}

# Maps Odds API full names ("UCLA Bruins") to BartTorvik/KenPom school names ("ucla")
# Maps Odds API full names ("UCLA Bruins") to BartTorvik/KenPom school names ("ucla")
NCAAB_ALIASES = {
    "uconn": "connecticut", "connecticut": "connecticut",
    "ole miss": "mississippi", "nc state": "north carolina st.",
    "pittsburgh": "pitt", "smu": "southern methodist",
    "tcu": "texas christian", "ucf": "central florida",
    "byu": "brigham young", "lsu": "louisiana st.",
    "st. john's": "st. john's", "st. john's red storm": "st. john's",
    "miami": "miami fl", "miami hurricanes": "miami fl", "miami (oh) redhawks": "miami oh",
    "usc": "USC", "ucla": "ucla", "ucla bruins": "ucla",
    "penn state": "penn st.", "penn state nittany lions": "penn st.",
    "ohio state": "ohio st.", "ohio state buckeyes": "ohio st.",
    "michigan state": "michigan st.", "michigan state spartans": "michigan st.",
    "iowa state": "iowa st.", "iowa state cyclones": "iowa st.",
    "kansas state": "kansas st.",
    "kansas st": "kansas state",
    "kansas st.": "kansas state",
    "kansas st wildcats": "kansas state",
    "kansas state wildcats": "kansas state",
    "oklahoma state": "oklahoma st.",
    "mississippi state": "mississippi st.",
    "florida state": "florida st.", "florida state seminoles": "florida st.", "florida st seminoles": "florida st.",
    "arizona state": "arizona st.",
    "jackson st tigers": "jackson st.", "memphis tigers": "memphis",
    "alcorn st braves": "alcorn st.",
    "arizona st sun devils": "arizona st.",
    "arkansas st red wolves": "arkansas st.",
    "arkansas-little rock trojans": "little rock",
    "bethune-cookman wildcats": "bethune cookman",
    "boston univ. terriers": "boston university",
    "central connecticut st blue devils": "central connecticut",
    "chicago st cougars": "chicago st.",
    "colorado st rams": "colorado st.",
    "east tennessee st buccaneers": "east tennessee st.",
    "gw revolutionaries": "george washington",
    "gardner-webb bulldogs": "gardner webb",
    "georgia st panthers": "georgia st.",
    "hawai'i rainbow warriors": "hawaii",
    "illinois st redbirds": "illinois st.",
    "indiana st sycamores": "indiana st.",
    "long beach st 49ers": "long beach st.",
    "loyola (chi) ramblers": "loyola chicago",
    "loyola (md) greyhounds": "loyola md",
    "maryland-eastern shore hawks": "maryland eastern shore",
    "michigan st spartans": "michigan st.",
    "mississippi st bulldogs": "mississippi st.",
    "montana st bobcats": "montana st.",
    "morehead st eagles": "morehead st.",
    "mt. st. mary's mountaineers": "mount st. mary's",
    "murray st racers": "murray st.",
    "new orleans privateers": "new orleans",
    "lsu new orleans privateers": "new orleans",
    "nicholls st colonels": "nicholls",
    "nicholls state colonels": "nicholls",
    "nicholls st": "nicholls",
    "nicholls state": "nicholls",
    "nc state wolfpack": "north carolina st.",
    "northwestern st demons": "northwestern st.",
    "oklahoma st cowboys": "oklahoma st.",
    "oregon st beavers": "oregon st.",
    "se missouri st redhawks": "southeast missouri st.",
    "san josé st spartans": "san jose st.",
    "tenn-martin skyhawks": "tennessee martin",
    "tennessee st tigers": "tennessee st.",
    "ul monroe warhawks": "louisiana monroe",
    "umkc kangaroos": "kansas city",
    "washington st cougars": "washington st.",
    "wright st raiders": "wright st.",
    "youngstown st penguins": "youngstown st.",
    "sam houston st bearkats": "sam houston st.",
    "cleveland st vikings": "cleveland st.",
    "arkansas-pine bluff golden lions": "arkansas pine bluff",
    "north florida ospreys": "north florida",
    "cal baptist lancers": "california baptist",
    "delaware st hornets": "delaware st.",
    "grambling st tigers": "grambling st.",
    "appalachian st mountaineers": "appalachian st.",
    "florida int'l": "fiu",
    "florida international": "fiu",
    "siu-edwardsville": "siue",
    "siu edwardsville": "siue",
    "prairie view": "prairie view a&m",
    "texas a&m-cc": "texas a&m corpus chris",
    "texas a&m-corpus christi": "texas a&m corpus chris", 
    "se louisiana": "southeastern louisiana",
    "se louisiana lions": "southeastern louisiana",   
    "pennsylvania quakers": "penn",
    "csu fullerton titans": "cal st. fullerton",
    "csu fullerton": "cal st. fullerton",
    "cal state fullerton titans": "cal st. fullerton",
    "csu bakersfield roadrunners": "cal st. bakersfield",
    "csu bakersfield": "cal st. bakersfield",
    "csu northridge matadors": "cal st. northridge",
    "csu northridge": "cal st. northridge",
    "csu northridge matadors": "csun",
    "csu northridge": "csun",
    "cal state northridge matadors": "csun",
    "cal st. northridge matadors": "csun",
    "csun matadors": "csun",
    "iupui jaguars": "iu indy",
    "iupui": "iu indy",
    "mississippi valley st delta devils": "mississippi valley st.",
    "mississippi valley state delta devils": "mississippi valley st.",
    "miss valley st delta devils": "mississippi valley st.",
    "miss valley state delta devils": "mississippi valley st.",
    "mississippi valley st": "mississippi valley st.",
    "mississippi valley state": "mississippi valley st.",
    "n colorado bears": "northern colorado",
    "n colorado": "northern colorado"


}

def _clean_team_key(name):
    s = str(name).replace("*", "").lower().strip()
    return re.sub(r"\s+", " ", s)


# ==========================================
# 1. NBA ADVANCED METRICS (Basketball-Reference)
# ==========================================
def fetch_nba_stats():
    """Fetches NBA Efficiency, Pace, Four Factors, Shooting & Style splits from Basketball-Reference."""
    now = datetime.datetime.now()
    target_season = now.year + 1 if now.month >= 10 else now.year
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"}

    for season in [target_season, target_season - 1]:
        url = f"https://www.basketball-reference.com/leagues/NBA_{season}.html"
        print(f"🏀 [NBA] Fetching Advanced & Four Factors data for {season-1}-{str(season)[-2:]} season...")
        try:
            res = requests.get(url, headers=headers, timeout=15)
            if res.status_code != 200:
                continue

            # Uncomment hidden B-Ref tables if needed
            clean_html = res.text.replace("<!--", "").replace("-->", "")
            soup_tables = pd.read_html(io.StringIO(clean_html))

            adv_df = None
            team_pg_df = None
            opp_pg_df = None

            for df in soup_tables:
                cols_str = " ".join([str(c) for c in df.columns])
                if "ORtg" in cols_str and "DRtg" in cols_str and "Pace" in cols_str:
                    adv_df = df.copy()
                elif "3P%" in cols_str and "2P%" in cols_str and "AST" in cols_str and "FG" in cols_str:
                    # First table with 3P%/2P% is Team Per Game, second is Opponent Per Game
                    if team_pg_df is None:
                        team_pg_df = df.copy()
                    elif opp_pg_df is None:
                        opp_pg_df = df.copy()

            if adv_df is None:
                continue

            # Flatten MultiIndex on Advanced Table
            if isinstance(adv_df.columns, pd.MultiIndex):
                flat_cols = []
                for col in adv_df.columns.values:
                    top, bot = str(col[0]), str(col[1])
                    if "Offense" in top:
                        flat_cols.append(f"Off_{bot}")
                    elif "Defense" in top:
                        flat_cols.append(f"Def_{bot}")
                    else:
                        flat_cols.append(bot)
                adv_df.columns = flat_cols

            adv_df = adv_df[adv_df["Team"].notna()].copy()
            adv_df = adv_df[~adv_df["Team"].astype(str).str.contains("Average|Team|Division", case=False)].copy()
            adv_df["W"] = pd.to_numeric(adv_df.get("W", 0), errors="coerce").fillna(0)
            adv_df["L"] = pd.to_numeric(adv_df.get("L", 0), errors="coerce").fillna(0)

            # If current season hasn't tipped off yet (0 games played), fall back to prior season
            if (adv_df["W"].sum() + adv_df["L"].sum()) == 0 and season == target_season:
                print(f"ℹ️ [NBA] {season} has 0 games played yet. Loading {season-1} baseline stats...")
                continue

            adv_df["clean_team"] = adv_df["Team"].apply(_clean_team_key)

            # Map optional shooting & style splits from Per-Game tables
            if team_pg_df is not None and opp_pg_df is not None:
                team_pg_df = team_pg_df[team_pg_df["Team"].notna()].copy()
                opp_pg_df = opp_pg_df[opp_pg_df["Team"].notna()].copy()
                team_pg_df["clean_team"] = team_pg_df["Team"].apply(_clean_team_key)
                opp_pg_df["clean_team"] = opp_pg_df["Team"].apply(_clean_team_key)

                for c in ["FG", "FGA", "3PA", "3P%", "2P%", "FT%", "AST"]:
                    if c in team_pg_df.columns:
                        team_pg_df[c] = pd.to_numeric(team_pg_df[c], errors="coerce")
                    if c in opp_pg_df.columns:
                        opp_pg_df[c] = pd.to_numeric(opp_pg_df[c], errors="coerce")

                team_pg_df["Off_3P%"] = team_pg_df["3P%"] * 100.0
                team_pg_df["Off_2P%"] = team_pg_df["2P%"] * 100.0
                team_pg_df["Off_FT%"] = team_pg_df["FT%"] * 100.0
                team_pg_df["Off_AFGM"] = (team_pg_df["AST"] / team_pg_df["FG"]) * 100.0
                team_pg_df["Off_3PAr"] = (team_pg_df["3PA"] / team_pg_df["FGA"]) * 100.0

                opp_pg_df["Def_3P%"] = opp_pg_df["3P%"] * 100.0
                opp_pg_df["Def_2P%"] = opp_pg_df["2P%"] * 100.0
                opp_pg_df["Def_FT%"] = opp_pg_df["FT%"] * 100.0
                opp_pg_df["Def_AFGM"] = (opp_pg_df["AST"] / opp_pg_df["FG"]) * 100.0
                opp_pg_df["Def_3PAr"] = (opp_pg_df["3PA"] / opp_pg_df["FGA"]) * 100.0

                adv_df = adv_df.merge(
                    team_pg_df[["clean_team", "Off_3P%", "Off_2P%", "Off_FT%", "Off_AFGM", "Off_3PAr"]],
                    on="clean_team", how="left"
                ).merge(
                    opp_pg_df[["clean_team", "Def_3P%", "Def_2P%", "Def_FT%", "Def_AFGM", "Def_3PAr"]],
                    on="clean_team", how="left"
                )

            # Standardize numeric columns
            e_fg_off = next((c for c in adv_df.columns if "Off" in c and "eFG" in c), "eFG%")
            tov_off = next((c for c in adv_df.columns if "Off" in c and "TOV" in c), "TOV%")
            orb_off = next((c for c in adv_df.columns if "Off" in c and "ORB" in c), "ORB%")
            ftr_off = next((c for c in adv_df.columns if "Off" in c and "FT/FGA" in c), "FTr")

            e_fg_def = next((c for c in adv_df.columns if "Def" in c and "eFG" in c), e_fg_off)
            tov_def = next((c for c in adv_df.columns if "Def" in c and "TOV" in c), tov_off)
            drb_def = next((c for c in adv_df.columns if "Def" in c and "DRB" in c), "DRB%")
            ftr_def = next((c for c in adv_df.columns if "Def" in c and "FT/FGA" in c), ftr_off)

            for col in ["ORtg", "DRtg", "NRtg", "Pace", "SOS", e_fg_off, tov_off, orb_off, ftr_off, e_fg_def, tov_def, drb_def, ftr_def]:
                if col in adv_df.columns:
                    adv_df[col] = pd.to_numeric(adv_df[col], errors="coerce")

            # Convert decimal percentages (0.542 -> 54.2) and DRB% -> Opp ORB% Allowed
            adv_df["off_efg_val"] = adv_df[e_fg_off] * 100.0
            adv_df["def_efg_val"] = adv_df[e_fg_def] * 100.0
            adv_df["off_ftr_val"] = adv_df[ftr_off] * 100.0
            adv_df["def_ftr_val"] = adv_df[ftr_def] * 100.0
            adv_df["off_orb_val"] = adv_df[orb_off]
            adv_df["def_orb_val"] = 100.0 - adv_df[drb_def]  # Opponent ORB% allowed (KenPom convention)

            # Calculate Ranks (1-30)
            adv_df["rank"] = adv_df["NRtg"].rank(ascending=False, method="min")
            adv_df["adj_oe_rk"] = adv_df["ORtg"].rank(ascending=False, method="min")
            adv_df["adj_de_rk"] = adv_df["DRtg"].rank(ascending=True, method="min")
            adv_df["tempo_rk"] = adv_df["Pace"].rank(ascending=False, method="min")
            adv_df["sos_rk"] = adv_df["SOS"].rank(ascending=False, method="min")

            adv_df["off_efg_rk"] = adv_df["off_efg_val"].rank(ascending=False, method="min")
            adv_df["def_efg_rk"] = adv_df["def_efg_val"].rank(ascending=True, method="min")
            adv_df["off_tov_rk"] = adv_df[tov_off].rank(ascending=True, method="min")   # Lower Off TOV% is better
            adv_df["def_tov_rk"] = adv_df[tov_def].rank(ascending=False, method="min")  # Higher Forced TOV% is better
            adv_df["off_orb_rk"] = adv_df["off_orb_val"].rank(ascending=False, method="min")
            adv_df["def_orb_rk"] = adv_df["def_orb_val"].rank(ascending=True, method="min")
            adv_df["off_ftr_rk"] = adv_df["off_ftr_val"].rank(ascending=False, method="min")
            adv_df["def_ftr_rk"] = adv_df["def_ftr_val"].rank(ascending=True, method="min")

            for split_col, asc in [
                ("Off_3P%", False), ("Def_3P%", True),
                ("Off_2P%", False), ("Def_2P%", True),
                ("Off_FT%", False), ("Def_FT%", True),
                ("Off_3PAr", False), ("Def_3PAr", True),
                ("Off_AFGM", False), ("Def_AFGM", True),
            ]:
                if split_col in adv_df.columns:
                    adv_df[f"{split_col}_rk"] = adv_df[split_col].rank(ascending=asc, method="min")

            stats_map = {}
            for _, row in adv_df.iterrows():
                t_key = row["clean_team"]
                mascot = t_key.split()[-1]
                entry = {
                    "rank": f"{int(row['rank'])}",
                    "net_rtg": f"{row['NRtg']:+.1f}",
                    "adj_oe": f"{row['ORtg']:.1f}", "adj_oe_rk": f"{int(row['adj_oe_rk'])}",
                    "adj_de": f"{row['DRtg']:.1f}", "adj_de_rk": f"{int(row['adj_de_rk'])}",
                    "tempo": f"{row['Pace']:.1f}", "tempo_rk": f"{int(row['tempo_rk'])}",
                    "sos": f"{row['SOS']:+.2f}", "sos_rk": f"{int(row['sos_rk'])}",
                    "off_efg": f"{row['off_efg_val']:.1f}", "off_efg_rk": f"{int(row['off_efg_rk'])}",
                    "def_efg": f"{row['def_efg_val']:.1f}", "def_efg_rk": f"{int(row['def_efg_rk'])}",
                    "off_tov": f"{row[tov_off]:.1f}", "off_tov_rk": f"{int(row['off_tov_rk'])}",
                    "def_tov": f"{row[tov_def]:.1f}", "def_tov_rk": f"{int(row['def_tov_rk'])}",
                    "off_orb": f"{row['off_orb_val']:.1f}", "off_orb_rk": f"{int(row['off_orb_rk'])}",
                    "def_orb": f"{row['def_orb_val']:.1f}", "def_orb_rk": f"{int(row['def_orb_rk'])}",
                    "off_ftr": f"{row['off_ftr_val']:.1f}", "off_ftr_rk": f"{int(row['off_ftr_rk'])}",
                    "def_ftr": f"{row['def_ftr_val']:.1f}", "def_ftr_rk": f"{int(row['def_ftr_rk'])}",
                    "off_3p": f"{row.get('Off_3P%', 0):.1f}" if pd.notna(row.get("Off_3P%")) else "-",
                    "off_3p_rk": f"{int(row['Off_3P%_rk'])}" if pd.notna(row.get("Off_3P%_rk")) else "-",
                    "def_3p": f"{row.get('Def_3P%', 0):.1f}" if pd.notna(row.get("Def_3P%")) else "-",
                    "def_3p_rk": f"{int(row['Def_3P%_rk'])}" if pd.notna(row.get("Def_3P%_rk")) else "-",
                    "off_2p": f"{row.get('Off_2P%', 0):.1f}" if pd.notna(row.get("Off_2P%")) else "-",
                    "off_2p_rk": f"{int(row['Off_2P%_rk'])}" if pd.notna(row.get("Off_2P%_rk")) else "-",
                    "def_2p": f"{row.get('Def_2P%', 0):.1f}" if pd.notna(row.get("Def_2P%")) else "-",
                    "def_2p_rk": f"{int(row['Def_2P%_rk'])}" if pd.notna(row.get("Def_2P%_rk")) else "-",
                    "off_ft": f"{row.get('Off_FT%', 0):.1f}" if pd.notna(row.get("Off_FT%")) else "-",
                    "off_ft_rk": f"{int(row['Off_FT%_rk'])}" if pd.notna(row.get("Off_FT%_rk")) else "-",
                    "def_ft": f"{row.get('Def_FT%', 0):.1f}" if pd.notna(row.get("Def_FT%")) else "-",
                    "def_ft_rk": f"{int(row['Def_FT%_rk'])}" if pd.notna(row.get("Def_FT%_rk")) else "-",
                    "off_3par": f"{row.get('Off_3PAr', 0):.1f}" if pd.notna(row.get("Off_3PAr")) else "-",
                    "off_3par_rk": f"{int(row['Off_3PAr_rk'])}" if pd.notna(row.get("Off_3PAr_rk")) else "-",
                    "def_3par": f"{row.get('Def_3PAr', 0):.1f}" if pd.notna(row.get("Def_3PAr")) else "-",
                    "def_3par_rk": f"{int(row['Def_3PAr_rk'])}" if pd.notna(row.get("Def_3PAr_rk")) else "-",
                    "off_afgm": f"{row.get('Off_AFGM', 0):.1f}" if pd.notna(row.get("Off_AFGM")) else "-",
                    "off_afgm_rk": f"{int(row['Off_AFGM_rk'])}" if pd.notna(row.get("Off_AFGM_rk")) else "-",
                    "def_afgm": f"{row.get('Def_AFGM', 0):.1f}" if pd.notna(row.get("Def_AFGM")) else "-",
                    "def_afgm_rk": f"{int(row['Def_AFGM_rk'])}" if pd.notna(row.get("Def_AFGM_rk")) else "-",
                }
                stats_map[t_key] = entry
                stats_map[mascot] = entry

            print(f"✅ [NBA] Successfully parsed {len(adv_df)} NBA teams (Season {season}).")
            return stats_map

        except Exception as e:
            print(f"⚠️ [NBA] Error fetching season {season}: {e}")

    return {}


# ==========================================
# 2. NCAAB METRICS (Official KenPom API)
# ==========================================
def fetch_ncaab_stats():
    """Fetches official D-I Adjusted Efficiency, Tempo, Four Factors, Misc Stats, and Point Distribution from KenPom API."""
    headers = {
        "Authorization": f"Bearer {KENPOM_API_KEY}",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    }

    now = datetime.datetime.now()
    target_season = now.year + 1 if now.month >= 10 else now.year

    for season in [target_season, target_season - 1]:
        print(f"🏀 [NCAAB] Fetching Official KenPom API for {season}...")
        base_url = "https://kenpom.com/api.php"

        try:
            # 1. Ratings (Efficiencies, Tempo, SOS, Possession Length)
            res_ratings = requests.get(f"{base_url}?endpoint=ratings&y={season}", headers=headers, timeout=15)
            if res_ratings.status_code != 200:
                continue
            ratings_data = res_ratings.json()
            if not ratings_data:
                continue

            # 2. Four Factors
            res_ff = requests.get(f"{base_url}?endpoint=four-factors&y={season}", headers=headers, timeout=15)
            ff_data = {t["TeamName"]: t for t in res_ff.json()} if res_ff.status_code == 200 else {}

            # 3. Misc Stats (Shooting Splits, Style Components, Steals, Blocks)
            res_misc = requests.get(f"{base_url}?endpoint=misc-stats&y={season}", headers=headers, timeout=15)
            misc_data = {t["TeamName"]: t for t in res_misc.json()} if res_misc.status_code == 200 else {}

            # 4. Point Distribution
            res_pd = requests.get(f"{base_url}?endpoint=pointdist&y={season}", headers=headers, timeout=15)
            pd_data = {t["TeamName"]: t for t in res_pd.json()} if res_pd.status_code == 200 else {}

            stats_map = {}
            for row in ratings_data:
                team_name = str(row.get("TeamName", "")).strip()
                t_key = _clean_team_key(team_name)
                if not t_key:
                    continue

                entry = {
                    "rank": f"{int(row.get('RankAdjEM', 999))}",
                    "net_rtg": f"{row.get('AdjEM', 0.0):+.2f}",
                    "record": f"{row.get('Wins', 0)}-{row.get('Losses', 0)}",
                    "adj_oe": f"{row.get('AdjOE', 0.0):.1f}", "adj_oe_rk": f"{int(row.get('RankAdjOE', 0))}",
                    "adj_de": f"{row.get('AdjDE', 0.0):.1f}", "adj_de_rk": f"{int(row.get('RankAdjDE', 0))}",
                    "tempo": f"{row.get('AdjTempo', 0.0):.1f}", "tempo_rk": f"{int(row.get('RankAdjTempo', 0))}",
                    "sos": f"{row.get('SOS', 0.0):+.2f}", "sos_rk": f"{int(row.get('RankSOS', 0))}",
                    "apl_off": f"{row.get('APL_Off', 0.0):.1f}", "apl_off_rk": f"{int(row.get('RankAPL_Off', 0))}",
                    "apl_def": f"{row.get('APL_Def', 0.0):.1f}", "apl_def_rk": f"{int(row.get('RankAPL_Def', 0))}",
                    
                    "off_efg": "-", "off_efg_rk": "-", "def_efg": "-", "def_efg_rk": "-",
                    "off_tov": "-", "off_tov_rk": "-", "def_tov": "-", "def_tov_rk": "-",
                    "off_orb": "-", "off_orb_rk": "-", "def_orb": "-", "def_orb_rk": "-",
                    "off_ftr": "-", "off_ftr_rk": "-", "def_ftr": "-", "def_ftr_rk": "-",
                    
                    "off_3p": "-", "off_3p_rk": "-", "def_3p": "-", "def_3p_rk": "-",
                    "off_2p": "-", "off_2p_rk": "-", "def_2p": "-", "def_2p_rk": "-",
                    "off_ft": "-", "off_ft_rk": "-", "def_ft": "-", "def_ft_rk": "-",
                    
                    "off_3par": "-", "off_3par_rk": "-", "def_3par": "-", "def_3par_rk": "-",
                    "off_afgm": "-", "off_afgm_rk": "-", "def_afgm": "-", "def_afgm_rk": "-",
                    "off_blk": "-", "off_blk_rk": "-", "def_blk": "-", "def_blk_rk": "-",
                    "off_stl": "-", "off_stl_rk": "-", "def_stl": "-", "def_stl_rk": "-",
                    "off_nst": "-", "off_nst_rk": "-", "def_nst": "-", "def_nst_rk": "-",
                    
                    "off_pd_ft": "-", "off_pd_2p": "-", "off_pd_3p": "-"
                }

                if team_name in ff_data:
                    ff = ff_data[team_name]
                    entry.update({
                        "off_efg": f"{ff.get('eFG_Pct', 0):.1f}", "off_efg_rk": f"{ff.get('RankeFG_Pct', '-')}",
                        "def_efg": f"{ff.get('DeFG_Pct', 0):.1f}", "def_efg_rk": f"{ff.get('RankDeFG_Pct', '-')}",
                        "off_tov": f"{ff.get('TO_Pct', 0):.1f}", "off_tov_rk": f"{ff.get('RankTO_Pct', '-')}",
                        "def_tov": f"{ff.get('DTO_Pct', 0):.1f}", "def_tov_rk": f"{ff.get('RankDTO_Pct', '-')}",
                        "off_orb": f"{ff.get('OR_Pct', 0):.1f}", "off_orb_rk": f"{ff.get('RankOR_Pct', '-')}",
                        "def_orb": f"{ff.get('DOR_Pct', 0):.1f}", "def_orb_rk": f"{ff.get('RankDOR_Pct', '-')}",
                        "off_ftr": f"{ff.get('FT_Rate', 0):.1f}", "off_ftr_rk": f"{ff.get('RankFT_Rate', '-')}",
                        "def_ftr": f"{ff.get('DFT_Rate', 0):.1f}", "def_ftr_rk": f"{ff.get('RankDFT_Rate', '-')}"
                    })

                if team_name in misc_data:
                    mc = misc_data[team_name]
                    entry.update({
                        "off_3p": f"{mc.get('FG3Pct', 0):.1f}", "off_3p_rk": f"{mc.get('RankFG3Pct', '-')}",
                        "def_3p": f"{mc.get('OppFG3Pct', 0):.1f}", "def_3p_rk": f"{mc.get('RankOppFG3Pct', '-')}",
                        "off_2p": f"{mc.get('FG2Pct', 0):.1f}", "off_2p_rk": f"{mc.get('RankFG2Pct', '-')}",
                        "def_2p": f"{mc.get('OppFG2Pct', 0):.1f}", "def_2p_rk": f"{mc.get('RankOppFG2Pct', '-')}",
                        "off_ft": f"{mc.get('FTPct', 0):.1f}", "off_ft_rk": f"{mc.get('RankFTPct', '-')}",
                        "def_ft": f"{mc.get('OppFTPct', 0):.1f}", "def_ft_rk": f"{mc.get('RankOppFTPct', '-')}",
                        "off_3par": f"{mc.get('F3GRate', 0):.1f}", "off_3par_rk": f"{mc.get('RankF3GRate', '-')}",
                        "def_3par": f"{mc.get('OppF3GRate', 0):.1f}", "def_3par_rk": f"{mc.get('RankOppF3GRate', '-')}",
                        "off_afgm": f"{mc.get('ARate', 0):.1f}", "off_afgm_rk": f"{mc.get('RankARate', '-')}",
                        "def_afgm": f"{mc.get('OppARate', 0):.1f}", "def_afgm_rk": f"{mc.get('RankOppARate', '-')}",
                        "off_blk": f"{mc.get('BlockPct', 0):.1f}", "off_blk_rk": f"{mc.get('RankBlockPct', '-')}",
                        "def_blk": f"{mc.get('OppBlockPct', 0):.1f}", "def_blk_rk": f"{mc.get('RankOppBlockPct', '-')}",
                        "off_stl": f"{mc.get('StlRate', 0):.1f}", "off_stl_rk": f"{mc.get('RankStlRate', '-')}",
                        "def_stl": f"{mc.get('OppStlRate', 0):.1f}", "def_stl_rk": f"{mc.get('RankOppStlRate', '-')}",
                        "off_nst": f"{mc.get('NSTRate', 0):.1f}", "off_nst_rk": f"{mc.get('RankNSTRate', '-')}",
                        "def_nst": f"{mc.get('OppNSTRate', 0):.1f}", "def_nst_rk": f"{mc.get('RankOppNSTRate', '-')}"
                    })

                if team_name in pd_data:
                    pd_row = pd_data[team_name]
                    entry.update({
                        "off_pd_ft": f"{pd_row.get('OffFt', 0):.1f}",
                        "off_pd_2p": f"{pd_row.get('OffFg2', 0):.1f}",
                        "off_pd_3p": f"{pd_row.get('OffFg3', 0):.1f}"
                    })

                stats_map[t_key] = entry

            # --- NEW: Inject aliases directly into the dictionary ---
            for alias_key, kp_key in NCAAB_ALIASES.items():
                if kp_key in stats_map:
                    stats_map[alias_key] = stats_map[kp_key]

            print(f"✅ [NCAAB] Successfully parsed {len(stats_map)} D-I teams from KenPom API (Season {season}).")
            return stats_map

        except Exception as e:
            print(f"⚠️ [NCAAB] Error fetching KenPom API for {season}: {e}")

    return {}


_FANMATCH_CACHE = None

def fetch_kenpom_fanmatch(top_n=5):
    """Fetches today's KenPom FanMatch slate via the official API and returns the top N games by Thrill Score."""
    global _FANMATCH_CACHE
    if _FANMATCH_CACHE is not None:
        return _FANMATCH_CACHE if top_n is None else _FANMATCH_CACHE[:top_n]

    today_str = datetime.datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    url = f"https://kenpom.com/api.php?endpoint=fanmatch&d={today_str}"
    headers = {
        "Authorization": f"Bearer {KENPOM_API_KEY}",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    }

    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            games = res.json()
            if isinstance(games, list):
                games.sort(key=lambda g: float(g.get("ThrillScore") or 0), reverse=True)
                _FANMATCH_CACHE = games
                return _FANMATCH_CACHE if top_n is None else _FANMATCH_CACHE[:top_n]
        else:
            print(f"⚠️ [KenPom FanMatch] HTTP {res.status_code}")
    except Exception as e:
        print(f"⚠️ [KenPom FanMatch] Error: {e}")

    _FANMATCH_CACHE = []
    return []


def get_ncaab_matchup_sep(away_team, home_team):
    """Returns 'at' for campus home games and 'vs.' for neutral-site games using today's cached FanMatch slate."""
    fm_games = fetch_kenpom_fanmatch(top_n=None)
    if not fm_games:
        return "at"

    def _norm(name):
        s = _clean_team_key(re.sub(r"^\(\d+\)\s*", "", name))
        for alias_k, target_v in sorted(NCAAB_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
            a_clean = _clean_team_key(alias_k)
            if s == a_clean or s.startswith(a_clean + " "):
                return _clean_team_key(target_v)
        return s

    a_norm = _norm(away_team)
    h_norm = _norm(home_team)

    def _matches(odds_norm, kp_raw):
        kp = _clean_team_key(kp_raw)
        kp_no_dot = kp.replace(".", "")
        o_no_dot = odds_norm.replace(".", "")
        return (
            o_no_dot == kp_no_dot
            or o_no_dot.startswith(kp_no_dot + " ")
            or kp_no_dot.startswith(o_no_dot + " ")
        )

    for g in fm_games:
        v = g.get("Visitor", "")
        h = g.get("Home", "")
        if (_matches(a_norm, v) and _matches(h_norm, h)) or (_matches(a_norm, h) and _matches(h_norm, v)):
            return "at" if str(g.get("Location", "")).strip().lower() == "home" else "vs."

    return "at"

# ==========================================
# 3. DAILY CACHE ROUTER
# ==========================================
def fetch_all_basketball_stats(league):
    """Router for NBA and NCAAB metrics with daily JSON caching."""
    league_key = league.upper()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    cache_file = os.path.join(base_dir, "basketball_stats_cache.json")
    today_str = datetime.datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    force_refresh = "--refresh" in sys.argv

    cache_data = {}
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cache_data = json.load(f)
        except Exception as e:
            print(f"⚠️ Basketball stats cache read error: {e}")

    if not force_refresh and cache_data.get("date") == today_str and cache_data.get(league_key):
        print(f"📦 [BASKETBALL CACHE] Loaded today's {league_key} metrics from cache.")
        return cache_data[league_key]

    fresh_stats = fetch_nba_stats() if league_key == "NBA" else fetch_ncaab_stats()

    if fresh_stats:
        if cache_data.get("date") != today_str:
            cache_data = {"date": today_str}
        cache_data[league_key] = fresh_stats
        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(cache_data, f)
            print(f"💾 [BASKETBALL CACHE] Saved fresh {league_key} metrics for {today_str}.")
        except Exception as e:
            print(f"⚠️ Basketball stats cache write error: {e}")
        return fresh_stats
    elif cache_data.get(league_key):
        print(f"⚠️ Live {league_key} fetch failed; falling back to cached stats.")
        return cache_data[league_key]

    return {}


# ==========================================
# 4. KENPOM SCOUTING REPORT HTML BUILDER
# ==========================================
# ==========================================
# 4. KENPOM SCOUTING REPORT HTML BUILDER
# ==========================================
def _lookup_team_stats(team_name, league, global_stats):
    t_clean = _clean_team_key(re.sub(r"^\(\d+\)\s*", "", team_name))
    if not global_stats:
        return {}

    if league.upper() == "NBA":
        mascot = t_clean.split()[-1]
        return global_stats.get(t_clean) or global_stats.get(mascot) or {}

    # Build a normalized lookup map so "Kansas St.", "Kansas St", and "Kansas State" all resolve safely
    norm_stats = {}
    for k, v in global_stats.items():
        k_low = k.lower().strip()
        k_no_dot = k_low.replace(".", "")
        norm_stats[k_low] = v
        norm_stats[k_no_dot] = v
        norm_stats[re.sub(r"\bst\.?\b", "state", k_no_dot)] = v
        norm_stats[re.sub(r"\bstate\b", "st", k_no_dot)] = v

    # 1. NCAAB Alias Matching (Longest alias first so "kansas st" is checked before "kansas")
    for alias_k, target_v in sorted(NCAAB_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        alias_clean = _clean_team_key(alias_k)
        if t_clean == alias_clean or t_clean.startswith(alias_clean + " "):
            target_low = target_v.lower().strip()
            hit = norm_stats.get(target_low) or norm_stats.get(target_low.replace(".", ""))
            if hit:
                return hit

    # 2. Try exact match
    if t_clean in norm_stats:
        return norm_stats[t_clean]

    # 3. Prefix words without mascot (e.g. "Kansas St Wildcats" -> "kansas st")
    words = t_clean.split()
    has_modifier = bool(re.search(r"\b(st|state|tech|a&m|international|intl)\b", t_clean))

    for i in range(len(words) - 1, 0, -1):
        candidate = " ".join(words[:i])

        # Anti-greedy safety check: Don't let a "State/St/Tech/A&M" school match a base school
        if has_modifier and not re.search(r"\b(st|state|tech|a&m|international|intl)\b", candidate):
            continue

        if candidate in norm_stats:
            return norm_stats[candidate]

    return {}


def build_basketball_matchup_html(away_team, home_team, league, global_stats):
    """Renders a KenPom-style Scouting Report table with Offense/Defense splits and percentile color cells."""
    away_data = _lookup_team_stats(away_team, league, global_stats)
    home_data = _lookup_team_stats(home_team, league, global_stats)

    if not away_data and not home_data:
        return ""

    max_teams = 30 if league.upper() == "NBA" else 364

    def kp_cell(val, rk_str, neutral=False):
        """Builds a KenPom-styled heatmap cell: blue bold value + subscript rank."""
        if not val or val == "-" or not str(rk_str).isdigit():
            return f"<td style='padding: 4px 6px; color: #94a3b8;'>-</td>"

        rk = int(rk_str)
        pct = rk / max_teams

        if neutral:
            # Tempo / 3PA style cells use soft blue shading like KenPom
            bg = "#dbeafe" if pct <= 0.25 else "#e0e7ff" if pct >= 0.75 else "#f8fafc"
        else:
            # Green-to-Red 5-tier heatmap based on national percentile
            if pct <= 0.15:
                bg = "#bbf7d0"      # Deep KenPom Green (Top 15%)
            elif pct <= 0.35:
                bg = "#dcfce7"      # Soft Green (Top 35%)
            elif pct <= 0.65:
                bg = "#f8fafc"      # Neutral Middle
            elif pct <= 0.85:
                bg = "#fee2e2"      # Soft Red (Bottom 35%)
            else:
                bg = "#fecaca"      # Deep KenPom Red (Bottom 15%)

        return (
            f"<td style='background-color: {bg}; padding: 4px 6px; border: 1px solid #ffffff; border-radius: 3px;'>"
            f"<span style='color: #1d4ed8; font-weight: 700; font-size: 11px;'>{val}</span> "
            f"<span style='color: #334155; font-size: 9px; font-weight: 600;'>{rk}</span>"
            f"</td>"
        )

    def section_banner(title):
        return (
            f"<tr style='background-color: #e2e8f0; border-top: 1px solid #94a3b8; border-bottom: 1px solid #94a3b8;'>"
            f"<td colspan='5' style='padding: 3px 6px; font-weight: 700; font-size: 10px; color: #0f172a; text-align: center; letter-spacing: 0.4px;'>{title}</td>"
            f"</tr>"
        )

    def dual_row(label, key_prefix, neutral=False):
        a_off = kp_cell(away_data.get(f"off_{key_prefix}", "-"), away_data.get(f"off_{key_prefix}_rk", "-"), neutral)
        a_def = kp_cell(away_data.get(f"def_{key_prefix}", "-"), away_data.get(f"def_{key_prefix}_rk", "-"), neutral)
        h_off = kp_cell(home_data.get(f"off_{key_prefix}", "-"), home_data.get(f"off_{key_prefix}_rk", "-"), neutral)
        h_def = kp_cell(home_data.get(f"def_{key_prefix}", "-"), home_data.get(f"def_{key_prefix}_rk", "-"), neutral)
        return (
            f"<tr style='border-bottom: 1px solid #f1f5f9;'>"
            f"{a_off}{a_def}"
            f"<td style='padding: 4px 6px; font-weight: 600; color: #1e293b; font-size: 11px; background: #ffffff;'>{label}</td>"
            f"{h_off}{h_def}"
            f"</tr>"
        )

    # Top Efficiency Row
    a_oe = kp_cell(away_data.get("adj_oe", "-"), away_data.get("adj_oe_rk", "-"))
    a_de = kp_cell(away_data.get("adj_de", "-"), away_data.get("adj_de_rk", "-"))
    h_oe = kp_cell(home_data.get("adj_oe", "-"), home_data.get("adj_oe_rk", "-"))
    h_de = kp_cell(home_data.get("adj_de", "-"), home_data.get("adj_de_rk", "-"))

    # Spanning Tempo Row (Centered across Off/Def like KenPom)
    a_tempo_val, a_tempo_rk = away_data.get("tempo", "-"), away_data.get("tempo_rk", "-")
    h_tempo_val, h_tempo_rk = home_data.get("tempo", "-"), home_data.get("tempo_rk", "-")

    eff_label = "Adj. Efficiency" if league.upper() == "NCAAB" else "Off / Def Rating"
    tempo_label = "Adj. Tempo" if league.upper() == "NCAAB" else "Pace (Poss/48m)"

    html = f"""
    <div style="margin: 14px 0 10px 0; border: 1px solid #cbd5e1; border-radius: 8px; overflow: hidden; background: #ffffff; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;">
        <div style="background: #f8fafc; padding: 6px 10px; text-align: center; border-bottom: 1px solid #cbd5e1; font-weight: 800; font-size: 12px; color: #0f172a;">
            🏀 Scouting Report ({'D-I Adjusted' if league.upper() == 'NCAAB' else 'Per 100 Possessions'})
        </div>
        <table style="width: 100%; border-collapse: collapse; text-align: center; font-size: 11px;">
            <thead>
                <tr style="background-color: #0f172a; color: #ffffff;">
                    <th colspan="2" style="padding: 6px; width: 34%; border-right: 1px solid #334155;">{away_team} ({away_data.get('net_rtg', '-')})</th>
                    <th style="padding: 6px; width: 32%; color: #94a3b8; font-weight: 600;">Category</th>
                    <th colspan="2" style="padding: 6px; width: 34%; border-left: 1px solid #334155;">{home_team} ({home_data.get('net_rtg', '-')})</th>
                </tr>
                <tr style="background-color: #f1f5f9; color: #1d4ed8; font-size: 10px; font-weight: 700; border-bottom: 1px solid #cbd5e1;">
                    <th style="padding: 4px; width: 17%;">Offense</th>
                    <th style="padding: 4px; width: 17%;">Defense</th>
                    <th style="padding: 4px; width: 32%; color: #475569;">Metric</th>
                    <th style="padding: 4px; width: 17%;">Offense</th>
                    <th style="padding: 4px; width: 17%;">Defense</th>
                </tr>
            </thead>
            <tbody>
                <tr>
                    {a_oe}{a_de}
                    <td style="padding: 4px 6px; font-weight: 700; color: #0f172a;">{eff_label}</td>
                    {h_oe}{h_de}
                </tr>
                <tr>
                    <td colspan="2" style="background-color: #e0e7ff; padding: 4px; border: 1px solid #ffffff;">
                        <span style="color: #1d4ed8; font-weight: 700;">{a_tempo_val}</span>
                        <span style="color: #334155; font-size: 9px; font-weight: 600;">{a_tempo_rk}</span>
                    </td>
                    <td style="padding: 4px 6px; font-weight: 600; color: #1e293b;">{tempo_label}</td>
                    <td colspan="2" style="background-color: #e0e7ff; padding: 4px; border: 1px solid #ffffff;">
                        <span style="color: #1d4ed8; font-weight: 700;">{h_tempo_val}</span>
                        <span style="color: #334155; font-size: 9px; font-weight: 600;">{h_tempo_rk}</span>
                    </td>
                </tr>
                {section_banner("Four Factors")}
                {dual_row("Effective FG%:", "efg")}
                {dual_row("Turnover %:", "tov")}
                {dual_row("Off. Reb. %:", "orb")}
                {dual_row("FTA/FGA:", "ftr")}
                {section_banner("Miscellaneous Shooting Splits")}
                {dual_row("3P%:", "3p")}
                {dual_row("2P%:", "2p")}
                {dual_row("FT%:", "ft")}
                {section_banner("Style Components")}
                {dual_row("3PA/FGA:", "3par", neutral=True)}
                {dual_row("A/FGM (Ast%):", "afgm", neutral=True)}
                {section_banner("Strength of Schedule")}
                <tr>
                    <td colspan="2" style="background-color: #f8fafc; padding: 4px;">
                        <span style="color: #1d4ed8; font-weight: 700;">{away_data.get('sos', '-')}</span>
                        <span style="color: #334155; font-size: 9px; font-weight: 600;">{away_data.get('sos_rk', '-')}</span>
                    </td>
                    <td style="padding: 4px 6px; font-weight: 600; color: #1e293b;">Overall SOS:</td>
                    <td colspan="2" style="background-color: #f8fafc; padding: 4px;">
                        <span style="color: #1d4ed8; font-weight: 700;">{home_data.get('sos', '-')}</span>
                        <span style="color: #334155; font-size: 9px; font-weight: 600;">{home_data.get('sos_rk', '-')}</span>
                    </td>
                </tr>
            </tbody>
        </table>
    </div>
    """
    return html


# --- STANDALONE TEST BLOCK ---
# --- STANDALONE TEST BLOCK ---
if __name__ == "__main__":
    import json
    import os
    import requests
    print("🚀 Booting up KenPom Mapping Auditor...\n")
    
    # --- NEW: PEEK AT RAW KENPOM KEYS ---
    print("🔍 Checking raw KenPom data structure for Syracuse...")
    headers = {"Authorization": f"Bearer {KENPOM_API_KEY}"}
    test_res = requests.get("https://kenpom.com/api.php?endpoint=ratings&y=2027", headers=headers)
    if test_res.status_code == 200:
        for row in test_res.json():
            if "Syracuse" in str(row.get("TeamName", "")):
                print(f"\nSYRACUSE RAW KEYS: {list(row.keys())}\n")
                break

    # 1. Load the KenPom Dictionary
    ncaab_stats = fetch_all_basketball_stats("NCAAB")
    
    # 2. Quick Test Print 
    syracuse_data = ncaab_stats.get("syracuse", {})
    indiana_data = ncaab_stats.get("indiana", {})
    print(f"🧪 TEST SU RECORD -> Syracuse: {syracuse_data.get('record', 'MISSING')}")
    print(f"🧪 TEST SU RECORD -> Indiana: {indiana_data.get('record', 'MISSING')}\n")

    fm_top5 = fetch_kenpom_fanmatch(5)
    print(f"🔥 FanMatch Top 5 count: {len(fm_top5)}")
    if fm_top5:
        print("🔍 Sample FanMatch keys/values:", fm_top5[0])