# ⚽ KAMMELNA | كملنا

### YOUR GAME. YOUR PEOPLE.
**ناقصكم لاعب؟ كملنا.**

KAMMELNA is a sports community and marketplace platform that connects players, stadium owners, sports organizers, and sports service providers in one place.

Our goal is to make organizing sports activities easier by bringing stadium bookings, open matches, teams, tournaments, and sports services into one digital platform.

---

## 🚀 Project Overview

KAMMELNA provides an integrated sports ecosystem where users can discover stadiums, book facilities, join matches, create teams, participate in tournaments, and connect with sports service providers.

## ✨ Main Features

### 1. Accounts & Player Profiles
- User registration and authentication.
- Player profiles and sports information.
- Role-based permissions.
- Profile management.

### 2. Stadium Marketplace
- Browse available stadiums.
- Search and filter by city, type, and price.
- View stadium details and images.
- Stadium owners can manage their listings.

### 3. Stadium Booking
- View available booking slots.
- Book and cancel reservations.
- Manage personal bookings.
- Prevent overlapping reservations.

### 4. Matches & Community
- Create and discover open matches.
- Join or leave matches.
- Automatic waiting list management.
- View match participants.

### 5. AI Team Balancer
- Generate balanced sports teams.
- Consider player ratings and positions.
- Distribute players fairly between teams.

### 6. Tournaments
- Create and manage tournaments.
- Register teams.
- Generate knockout brackets.
- Create tournament posters.

### 7. Sports Services Marketplace

Discover and connect with:
- Photographers.
- Referees.
- Sports commentators.
- Jersey designers.

### 8. AI-Powered Features
- AI Team Balancer.
- AI Poster Generator.
- AI Sports Assistant.

### 9. Player Passport
A digital sports profile showcasing player statistics, achievements, ratings, and match history.

### 10. QR Attendance
- QR-based match attendance.
- Secure attendance verification.
- Prevent duplicate check-ins.

### 11. Player Reviews & MVP Voting
- Rate players after matches.
- Write match-related reviews.
- Vote for the match MVP.

### 12. Jersey Designer
Customize team jerseys with different colors, names, and numbers.

---

## 🎨 Design Identity

KAMMELNA follows a bold, energetic, and modern sports-tech design direction.

| Element | Design |
|---|---|
| Primary Color | Navy Blue |
| Accent Color | Electric Blue |
| Background | White |
| Style | Bold & Sporty |
| Layout | Responsive Design |

---

## 🛠️ Tech Stack

| Technology | Purpose |
|---|---|
| Python | Backend Programming |
| Django | Web Framework |
| Django ORM | Database Management |
| HTML5 | Page Structure |
| CSS3 | Styling |
| JavaScript | Interactive Features |
| SQLite / PostgreSQL | Database |
| Git & GitHub | Version Control |
| AI APIs | AI Integration |

---

## 📁 Project Structure

```text
KAMMELNA/
│
├── config/
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
│
├── accounts/
├── stadiums/
├── bookings/
├── matches/
├── teams/
├── tournaments/
├── marketplace/
├── reviews/
├── ai_assistant/
├── dashboard/
│
├── templates/
├── static/
├── media/
│
├── .env.example
├── .gitignore
├── manage.py
├── requirements.txt
└── README.md
```

*The project structure may evolve during development.*

---

## ⚙️ Installation & Setup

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

Create a `.env` file using `.env.example` as a reference.

Example:

```env
SECRET_KEY=your-secret-key
DEBUG=True
AI_API_KEY=your-ai-api-key
```

Never commit your actual `.env` file or secret keys.

### 6. Apply database migrations

```bash
python manage.py migrate
```

### 7. Create an administrator account

```bash
python manage.py createsuperuser
```

### 8. Run the development server

```bash
python manage.py runserver
```

Visit:

http://127.0.0.1:8000/

---

## 🤝 Team Collaboration

KAMMELNA uses Git and GitHub for collaborative development.

We follow the **Fork & Pull Request Workflow** to allow team members to work independently while keeping the main repository organized.

### Contribution Workflow

**Step 1 — Fork the repository**

Open the original KAMMELNA repository on GitHub and click the Fork button.

**Step 2 — Clone your fork**

```bash
git clone https://github.com/YOUR-USERNAME/KAMMELNA.git
cd KAMMELNA
```

**Step 3 — Add the original repository as upstream**

```bash
git remote add upstream https://github.com/OWNER-USERNAME/KAMMELNA.git
```

**Step 4 — Create a feature branch**

```bash
git checkout -b feature/your-feature-name
```

**Step 5 — Make changes and commit**

```bash
git add .
git commit -m "Add your feature description"
```

**Step 6 — Push your branch**

```bash
git push origin feature/your-feature-name
```

**Step 7 — Open a Pull Request**

Go to your fork on GitHub and create a Pull Request targeting the original repository's `main` branch.

The repository owner will review and merge the changes.

### Keep Your Fork Updated

Before starting new work:

```bash
git checkout main
git fetch upstream
git merge upstream/main
git push origin main
```

Create a new feature branch after updating your fork.

### Contribution Guidelines

- Do not push directly to the `main` branch.
- Create a separate branch for every feature or bug fix.
- Use clear and descriptive commit messages.
- Include Django migrations when modifying models.
- Test your changes before submitting a Pull Request.
- Never commit `.env`, virtual environments, or local database files.
- Coordinate changes to shared models and application structure.

---

## 🔐 Security & Business Rules

KAMMELNA follows essential security and business rules:

- Prevent overlapping stadium reservations.
- Validate booking dates and availability.
- Restrict actions according to user permissions.
- Prevent duplicate match participation.
- Automatically manage waiting lists.
- Validate player reviews and MVP voting.
- Use secure QR attendance tokens.
- Protect private configuration and API keys.

---

## 📌 Project Status

**Development in Progress**

Features are being implemented incrementally.

---

## 👥 Project Team

| Team Member | Responsibility |
|---|---|
| Mustafa Al Ali | Project Development |
| [Partner Name] | Project Development |

---

## 🎓 Project Purpose

KAMMELNA is a collaborative software engineering project demonstrating practical web development, database design, business logic, AI integration, and team collaboration using modern development tools.

---

<p align="center">

### KAMMELNA | كملنا

**YOUR GAME. YOUR PEOPLE.**

ناقصكم لاعب؟ كملنا.

</p>