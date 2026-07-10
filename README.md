# CampusCraft

A closed-campus C2C marketplace for verified student creators.

## Core features
- Student registration with admin verification
- Buyer, seller and admin roles
- Seller product submission and admin approval
- Product search, category filtering and sorting
- Cart with stock validation and total calculation
- Automatic inventory reduction after order placement
- Pay on Pickup workflow
- Order statuses and pickup notes
- Wishlist
- Creator profiles
- Custom art requests
- In-app notifications
- Responsive artistic UI

## Run locally
1. Install Python 3.11+ and MongoDB, or create a MongoDB Atlas database.
2. Open this folder in VS Code.
3. Create a virtual environment:
   `python -m venv .venv`
4. Activate it on Windows:
   `.venv\Scripts\activate`
5. Install packages:
   `pip install -r requirements.txt`
6. Copy `.env.example` to `.env` and add your MongoDB Atlas connection string.
7. Create an admin:
   `flask --app app create-admin`
8. Run:
   `flask --app app run --debug`
9. Open `http://127.0.0.1:5000`

## Important academic note
This is a functional prototype. Before real institutional use, add official college-domain/identity verification, CSRF protection, stronger file storage, audit logs, privacy policy, rate limiting, transactional inventory handling, and formal security testing.
