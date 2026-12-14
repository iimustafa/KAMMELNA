# ⚽ KAMMELNA | كملنا

<div align="center">

### YOUR GAME. YOUR PEOPLE.

**ناقصكم لاعب؟ كملنا.**

A smarter way to connect, play, compete, and grow together.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-Web_Framework-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![JavaScript](https://img.shields.io/badge/JavaScript-ES6-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)](https://developer.mozilla.org/en-US/docs/Web/JavaScript)
[![GitHub](https://img.shields.io/badge/GitHub-Collaboration-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/)

</div>

---

## 🔵 About KAMMELNA

**KAMMELNA** is an all-in-one sports community and marketplace platform designed to bring players, stadium owners, organizers, and sports service providers together.

Whether you're looking for a player to complete your team, a stadium to book, a tournament to join, or a sports professional to work with — KAMMELNA brings everything together in one place.

Our mission is simple:

> Make sports more accessible, connected, and enjoyable for everyone.

---

## 🚀 What Can You Do With KAMMELNA?

<table>
<tr>
<td width="50%">

### 🏟️ Stadium Marketplace
- Discover sports facilities.
- Search by city, type, and price.
- View stadium details and photos.
- Manage stadium listings.

</td>
<td width="50%">

### 📅 Smart Bookings
- Check available time slots.
- Book stadiums online.
- Manage your reservations.
- Prevent booking conflicts.

</td>
</tr>
<tr>
<td width="50%">

### ⚽ Open Matches
- Discover available matches.
- Create your own matches.
- Join or leave a game.
- Automatic waiting lists.

</td>
<td width="50%">

### 🧠 AI Team Balancer
- Generate balanced teams.
- Consider player ratings.
- Distribute players by position.
- Improve match fairness.

</td>
</tr>
<tr>
<td width="50%">

### 🏆 Tournaments
- Organize tournaments.
- Register teams.
- Generate knockout brackets.
- Create tournament posters.

</td>
<td width="50%">

### 🛍️ Sports Marketplace
- Find photographers.
- Book referees.
- Connect with commentators.
- Discover jersey designers.

</td>
</tr>
<tr>
<td width="50%">

### 🎨 Jersey Designer
- Customize team jerseys.
- Choose colors.
- Add player names and numbers.

</td>
<td width="50%">

### 🤖 AI Sports Assistant
- Discover sports opportunities.
- Find relevant stadiums and matches.
- Get assistance with platform features.

</td>
</tr>
</table>

### ⭐ More Features

- **Player Passport:** Digital sports identity and player statistics.
- **QR Attendance:** Secure match check-in.
- **Player Reviews:** Rate and review players after matches.
- **MVP Voting:** Vote for the most valuable player.
- **Personal Dashboard:** Manage your sports activities in one place.
- **AI Poster Generator:** Create promotional match and tournament posters.

---

## 💡 Why KAMMELNA?

| Traditional Experience | With KAMMELNA |
|---|---|
| Searching manually for players | Discover and join open matches |
| Calling stadiums to check availability | Browse and book stadiums |
| Random team distribution | AI-assisted balanced teams |
| Managing tournaments manually | Digital tournament management |
| Searching across different providers | One sports services marketplace |

---

## 🎨 Brand Identity

<div align="center">

| Color | Brand Role | Hex Code |
|:---:|---|:---:|
| <img src="https://dummyimage.com/35x35/101D3A/101D3A.png" width="35" height="35" alt="Navy Blue"> | Navy Blue | `#101D3A` |
| <img src="https://dummyimage.com/35x35/1677FF/1677FF.png" width="35" height="35" alt="Electric Blue"> | Electric Blue | `#1677FF` |
| <img src="https://dummyimage.com/35x35/FFFFFF/FFFFFF.png" width="35" height="35" alt="White"> | White | `#FFFFFF` |

**Design Direction:** Bold · Energetic · Modern · Sports Technology

</div>

---

## 🛠️ Technology Stack

| Technology | Usage |
|---|---|
| Python | Backend development |
| Django | Web application framework |
| Django ORM | Database operations |
| HTML5 | Frontend structure |
| CSS3 | Styling and responsive layouts |
| JavaScript | Interactive functionality |
| SQLite / PostgreSQL | Database |
| Git & GitHub | Version control and collaboration |
| AI APIs | Intelligent platform features |

---

## 📂 Project Architecture

```text
KAMMELNA/
│
├── config/             # Django project configuration
│
├── accounts/           # Authentication and player profiles
├── stadiums/           # Stadium marketplace
├── bookings/           # Stadium reservations
├── matches/            # Open matches and participants
├── teams/              # Teams and AI team balancing
├── tournaments/        # Tournament management
├── marketplace/        # Sports service providers
├── reviews/            # Player reviews and MVP voting
├── ai_assistant/       # AI-powered services
├── dashboard/          # User dashboards
│
├── templates/          # HTML templates
├── static/             # CSS, JavaScript and assets
├── media/              # Uploaded media files
│
├── .env.example
├── .gitignore
├── requirements.txt
├── manage.py
└── README.md
```

*The architecture may evolve as the project develops.*

---

## ⚙️ Getting Started

Follow these steps to run KAMMELNA locally.

### Prerequisites

- Python 3.12+
- Git
- pip

### 1. Clone the repository

```bash
git clone https://github.com/OWNER-USERNAME/KAMMELNA.git

cd KAMMELNA
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
```

### 3. Activate the environment

**macOS / Linux**

```bash
source .venv/bin/activate
```

**Windows**

```bash
.venv\Scripts\activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure environment variables

Create a `.env` file in the project root using `.env.example` as a reference.

Example:

```env
SECRET_KEY=your-secret-key
DEBUG=True
AI_API_KEY=your-ai-api-key
```

**Important:** Never upload your actual `.env` file or expose API keys.

### 6. Apply database migrations

```bash
python manage.py migrate
```

### 7. Create an administrator account

```bash
python manage.py createsuperuser
```

### 8. Start the development server

```bash
python manage.py runserver
```

Open your browser:

**http://127.0.0.1:8000/**

---

## 🤝 Contributing & Team Collaboration

KAMMELNA is developed collaboratively using GitHub.

We follow the **Fork & Pull Request** workflow to maintain a clean and organized codebase.

### Contribution Workflow

**01 — Fork the Repository**

Click the `Fork` button on the original GitHub repository.

**02 — Clone Your Fork**

```bash
git clone https://github.com/YOUR-USERNAME/KAMMELNA.git

cd KAMMELNA
```

**03 — Connect the Original Repository**

```bash
git remote add upstream https://github.com/OWNER-USERNAME/KAMMELNA.git
```

**04 — Create a Feature Branch**

```bash
git checkout -b feature/your-feature-name
```

Examples:

```bash
git checkout -b feature/stadium-booking
git checkout -b feature/ai-team-balancer
git checkout -b feature/player-profile
```

**05 — Commit Your Changes**

```bash
git add .

git commit -m "Add stadium booking functionality"
```

**06 — Push Your Branch**

```bash
git push origin feature/your-feature-name
```

**07 — Submit a Pull Request**

Open your fork on GitHub and create a Pull Request targeting the original repository's `main` branch.

The repository owner will review the changes before merging.

### Keep Your Fork Updated

Before starting new work:

```bash
git checkout main

git fetch upstream

git merge upstream/main

git push origin main
```

Then create a new feature branch.

### Development Guidelines

- Never commit directly to `main`.
- Use descriptive branch names.
- Keep commits focused and meaningful.
- Include migrations when changing Django models.
- Test your changes before submitting a Pull Request.
- Do not commit `.env`, virtual environments, or local database files.
- Coordinate changes to shared models and application structure.

---

## 🔐 Security & Business Logic

KAMMELNA is designed with essential security and business rules:

- Role-based access control.
- Stadium ownership verification.
- Booking conflict prevention.
- Booking date and availability validation.
- Duplicate match participation prevention.
- Automatic waiting list promotion.
- Review and voting eligibility checks.
- Secure QR attendance tokens.
- Protected environment variables and API credentials.

---

## 🗺️ Project Roadmap

- [x] Project concept and planning.
- [x] Brand identity selection.
- [ ] Authentication and player profiles.
- [ ] Stadium marketplace.
- [ ] Stadium booking system.
- [ ] Open matches and waiting lists.
- [ ] AI team balancing.
- [ ] Tournament management.
- [ ] Sports services marketplace.
- [ ] AI assistant and poster generator.
- [ ] Player passport and QR attendance.
- [ ] Testing and final improvements.

---

## 👥 The Team

| Member | Role |
|---|---|
| Mustafa Osama Al Ali | Developer |
| Murad Musa Al Shehri | Developer |

---

## 🎓 Project Information

KAMMELNA is a collaborative software engineering project focused on building a practical sports platform using Django, modern web technologies, database design, and AI-powered features.

---

<div align="center">

# ⚽ KAMMELNA

### كملنا

**YOUR GAME. YOUR PEOPLE.**

ناقصكم لاعب؟ كملنا.

*Built for the love of the game.*

</div>