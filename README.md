# Mindreader
A locally-run character guessing game inspired by Akinator.
Designed to build itself over time. 
Feel free to fork and pull to add your new akinator_prob_db.json file. 
Any increase in the db content is welcome. 

## Run the website

Install the requirements and start Flask from the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app website.app run
```

Open <http://127.0.0.1:5000> to play. The game uses the repository's
`akinator_prob_db.json` file, so a correct guess updates an existing character's
profile, while a missed guess lets you add a character and an optional question
that distinguishes them from the incorrect guess. Those changes are saved for
future rounds. Database snapshots are written to `akinator_prob_db.backup.json`
at least every 24 hours while the web app is running. Completed website rounds
are counted in `stats.txt` and displayed on the home page. Set `FLASK_SECRET_KEY`
to a persistent random value when running the site across restarts or multiple
workers.

For deployment, keep the database, backup, and stats files on a writable
persistent volume. The backup scheduler runs in the web process and uses a
local file lock to coordinate workers sharing that filesystem. For multiple
hosts, run a single scheduled backup job against the shared volume instead of
starting one scheduler per host:

```sh
python3 -c 'from website.akinator2 import backup_database_if_due; backup_database_if_due()'
```

## Inspect and clean character data

The admin utility can report character counts, answer coverage, and duplicate
names without making changes:

```sh
python3 akinator_admin.py --inspect
```

Preview the database's validation and normalization changes, then explicitly
apply them if they look right:

```sh
python3 akinator_admin.py --clean
python3 akinator_admin.py --clean --apply
```

Cleaning drops invalid records/answers, normalizes question formatting and
probabilities, and reports duplicate names without merging them. The existing
interactive similarity review is still available with
`python3 akinator_admin.py --deduplicate`. All admin writes create a backup
before replacing the database. Use `--database /path/to/file.json` to inspect
or maintain a separate database.

Run the website tests with:

```sh
.venv/bin/python -m unittest discover -s tests
```

---Scalability---
Here is the Big O scalability equations: 

Key Variables
N: Total number of characters
Q: Total number of unique questions
L: Average number of questions per character
T: Average question length

Game Initialization
O(N(L + Q))

Game Loop
O(NQ)

Post Game (Learning Phase)
O(N + N log N + QT)



Total Complexity
O(N(L + Q) + N log N + QT)

Dominant Total Complexity
O(NQ)

Admin Script Complexity: 
O(N^2)
