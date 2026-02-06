from __future__ import annotations

import csv
import io
import os
import urllib.request
import zipfile


DICT_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data", "dictionaries",
)


def build_name_dictionary() -> list[str]:
    """
    Build a dictionary of names to test against.
    In a real app, this would load from census data, custom lists, etc.
    For now, a hardcoded sample to prove the concept works.
    """
    first_names = [
        "James", "John", "Robert", "Michael", "David", "William", "Richard",
        "Joseph", "Thomas", "Charles", "Christopher", "Daniel", "Matthew",
        "Anthony", "Mark", "Donald", "Steven", "Andrew", "Paul", "Joshua",
        "Mary", "Patricia", "Jennifer", "Linda", "Barbara", "Elizabeth",
        "Susan", "Jessica", "Sarah", "Karen", "Lisa", "Nancy", "Betty",
        "Margaret", "Sandra", "Ashley", "Dorothy", "Kimberly", "Emily",
        "Donna", "Michelle", "Carol", "Amanda", "Melissa", "Deborah",
        "Jonathan", "Benjamin", "Samuel", "Alexander", "Nicholas", "Tyler",
        "Nathan", "Peter", "George", "Edward", "Brian", "Jason", "Ryan",
        "Jacob", "Gary", "Timothy", "Jose", "Larry", "Jeffrey", "Frank",
        "Scott", "Eric", "Stephen", "Raymond", "Gregory", "Kevin", "Patrick",
    ]

    last_names = [
        "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia",
        "Miller", "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez",
        "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore",
        "Jackson", "Martin", "Lee", "Perez", "Thompson", "White",
        "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson",
        "Walker", "Young", "Allen", "King", "Wright", "Scott", "Torres",
        "Nguyen", "Hill", "Flores", "Green", "Adams", "Nelson", "Baker",
        "Hall", "Rivera", "Campbell", "Mitchell", "Carter", "Roberts",
        "Chen", "Wang", "Li", "Zhang", "Liu", "Kim", "Park", "Choi",
        "Patel", "Shah", "Singh", "Kumar", "Das", "Ali", "Khan",
    ]

    # Generate "First Last" combinations
    full_names = []
    for first in first_names:
        for last in last_names:
            full_names.append(f"{first} {last}")

    # Also include individual names for single-word redactions
    all_entries = first_names + last_names + full_names
    print(f"  Dictionary size: {len(all_entries):,} entries "
          f"({len(first_names)} first × {len(last_names)} last = {len(full_names):,} full names)")

    return all_entries


def download_census_surnames(output_path: str = None) -> list:
    """
    Download US Census 2010 surnames and return sorted list.

    The Census zip contains a CSV (Names_2010Census.csv) with columns:
        name, rank, count, prop100k, cum_prop100k, pctwhite, pctblack, ...
    Names are stored UPPERCASE; we title-case them for display.
    """
    if output_path is None:
        output_path = os.path.join(DICT_DIR, "surnames.txt")

    url = "https://www2.census.gov/topics/genealogy/2010surnames/names.zip"

    try:
        print(f"  Downloading Census surnames from {url} ...")
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (deredactor research tool)",
        })
        response = urllib.request.urlopen(req, timeout=60)
        zip_data = response.read()
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Failed to download Census surnames: {e}") from e

    names = []
    with zipfile.ZipFile(io.BytesIO(zip_data)) as zf:
        # Find the CSV file inside the zip
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            raise RuntimeError(f"No CSV file found in Census zip. Contents: {zf.namelist()}")

        with zf.open(csv_names[0]) as csv_file:
            # The Census CSV uses latin-1 encoding for some entries
            text_wrapper = io.TextIOWrapper(csv_file, encoding="latin-1")
            reader = csv.reader(text_wrapper)
            header = next(reader)  # skip header row

            for row in reader:
                if row and row[0].strip():
                    # Column 0 is the name (UPPERCASE) -- title-case it
                    name = row[0].strip().title()
                    names.append(name)

    names.sort()

    # Write to file
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        for name in names:
            f.write(name + "\n")

    return names


def download_ssa_firstnames(output_path: str = None) -> list:
    """
    Download SSA baby names and return deduplicated sorted list.

    The SSA zip contains files named yobXXXX.txt (one per year).
    Each file has lines: name,sex,count (e.g. "Mary,F,7065").
    We aggregate across all years and deduplicate.
    """
    if output_path is None:
        output_path = os.path.join(DICT_DIR, "firstnames.txt")

    urls = [
        "https://www.ssa.gov/oact/babynames/names.zip",
        "https://github.com/hadley/data-baby-names/raw/master/baby-names.csv",
    ]

    zip_data = None
    csv_fallback = None

    for url in urls:
        try:
            print(f"  Downloading SSA first names from {url} ...")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) "
                              "Chrome/120.0.0.0 Safari/537.36",
                "Accept": "*/*",
            })
            response = urllib.request.urlopen(req, timeout=60)
            data = response.read()
            if url.endswith(".csv"):
                csv_fallback = data
            else:
                zip_data = data
            break
        except (urllib.error.URLError, OSError) as e:
            print(f"  Warning: Failed to download from {url}: {e}")
            continue

    if zip_data is None and csv_fallback is None:
        raise RuntimeError("Failed to download SSA first names from all URLs")

    seen = set()

    if zip_data is not None:
        with zipfile.ZipFile(io.BytesIO(zip_data)) as zf:
            for filename in zf.namelist():
                if not filename.lower().startswith("yob") or not filename.lower().endswith(".txt"):
                    continue
                with zf.open(filename) as data_file:
                    text_wrapper = io.TextIOWrapper(data_file, encoding="utf-8")
                    for line in text_wrapper:
                        line = line.strip()
                        if not line:
                            continue
                        parts = line.split(",")
                        if len(parts) >= 3:
                            name = parts[0].strip().title()
                            if name:
                                seen.add(name)
    elif csv_fallback is not None:
        # CSV fallback format: year,name,percent,sex
        text = csv_fallback.decode("utf-8")
        for line in text.splitlines()[1:]:  # skip header
            parts = line.split(",")
            if len(parts) >= 2:
                name = parts[1].strip().strip('"').title()
                if name and name.isalpha():
                    seen.add(name)

    names = sorted(seen)

    # Write to file
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        for name in names:
            f.write(name + "\n")

    return names


def load_dictionary() -> tuple:
    """
    Load first names and last names from disk. Auto-download if missing.
    Falls back to the hardcoded dictionary from build_name_dictionary() if
    downloads fail.

    Returns:
        (first_names, last_names) -- two separate lists
    """
    firstnames_path = os.path.join(DICT_DIR, "firstnames.txt")
    surnames_path = os.path.join(DICT_DIR, "surnames.txt")

    # Auto-download if files don't exist
    if not os.path.exists(firstnames_path):
        os.makedirs(DICT_DIR, exist_ok=True)
        try:
            download_ssa_firstnames(output_path=firstnames_path)
        except RuntimeError as e:
            print(f"  Warning: {e}. Using hardcoded dictionary.")

    if not os.path.exists(surnames_path):
        os.makedirs(DICT_DIR, exist_ok=True)
        try:
            download_census_surnames(output_path=surnames_path)
        except RuntimeError as e:
            print(f"  Warning: {e}. Using hardcoded dictionary.")

    # Read from files if they exist
    first_names = []
    last_names = []

    if os.path.exists(firstnames_path):
        with open(firstnames_path, "r", encoding="utf-8") as f:
            first_names = [line.strip() for line in f if line.strip()]

    if os.path.exists(surnames_path):
        with open(surnames_path, "r", encoding="utf-8") as f:
            last_names = [line.strip() for line in f if line.strip()]

    # Fall back to hardcoded dictionary if download failed
    if not first_names or not last_names:
        all_entries = build_name_dictionary()
        # Extract individual names (not full names) from the hardcoded dict
        if not first_names:
            first_names = [n for n in all_entries if " " not in n and n[0].isupper()][:72]
        if not last_names:
            last_names = [n for n in all_entries if " " not in n and n[0].isupper()][72:137]

    return first_names, last_names
