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
future rounds. Set `FLASK_SECRET_KEY` to a persistent random value when running
the site across restarts or multiple workers.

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
