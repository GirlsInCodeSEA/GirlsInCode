import unittest
from unittest.mock import patch

import app as website
from test_app import Database

OWNER = 'owner@example.com'


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        website.app.config.update(TESTING=True, SECRET_KEY='test-secret', DASHBOARD_LOCKDOWN=True,
                                  ADMIN_EMAILS={OWNER})
        self.addCleanup(website.app.config.update, DASHBOARD_LOCKDOWN=False, ADMIN_EMAILS=set())
        self.client = website.app.test_client()
        self.db = Database()
        self.db.rows.update({
            'users': [{'id': 1, 'name': 'Team A', 'email': 'a@example.com', 'points': 0, 'password_hash': 'SECRET-HASH'},
                      {'id': 2, 'name': 'Team B', 'email': 'b@example.com', 'points': 0, 'password_hash': 'x'}],
            'coordinators': [],
            'competition_questions_2026': [
                {'id': 'B1', 'competition': '2026', 'position': 1, 'level': 'Beginner', 'title': 'Vowels', 'points': 10},
                {'id': 'I1', 'competition': '2026', 'position': 2, 'level': 'Intermediate', 'title': 'Fronts', 'points': 15}],
            'competition_solves_2026': [
                {'team_name': 'Team A', 'question_id': 'B1', 'points': 10, 'solved_at': '2026-12-06T02:10:00+00:00'},
                {'team_name': 'Team A', 'question_id': 'I1', 'points': 15, 'solved_at': '2026-12-06T02:30:00+00:00'}],
            'competition_submissions_2026': [
                {'id': 1, 'created_at': '2026-12-06T02:05:00+00:00', 'team_name': 'Team A', 'email': 'a@example.com',
                 'question_id': 'B1', 'output': '1', 'code': 'print(1)', 'code_filename': 'b1.py',
                 'classification': 'ai', 'correct': False, 'points_awarded': 0},
                {'id': 2, 'created_at': '2026-12-06T02:10:00+00:00', 'team_name': 'Team A', 'email': 'a@example.com',
                 'question_id': 'B1', 'output': '=SUM(A1)', 'code': 'print(65)', 'code_filename': 'b1.py',
                 'classification': 'human', 'correct': True, 'points_awarded': 10}],
        })
        for target in (patch.object(website, 'supabase', self.db), patch.object(website, 'model', None)):
            target.start()
            self.addCleanup(target.stop)

    def post(self, path, **data):
        with self.client.session_transaction() as session:
            session['_csrf_token'] = 'token'
        return self.client.post(path, data={'csrf_token': 'token', **data})

    def register(self, email, name='Someone', password='pw'):
        return self.post('/coordinator/signin', action='register', name=name, email=email, password=password)

    def login(self, email, password='pw'):
        return self.post('/coordinator/signin', action='login', email=email, password=password)

    def signed_in_as(self):
        with self.client.session_transaction() as session:
            return session.get('coordinator_email')

    def test_owner_is_approved_automatically(self):
        response = self.register(OWNER, 'Owner')
        self.assertTrue(response.headers['Location'].endswith('/coordinator'))
        self.assertEqual(self.db.rows['coordinators'][0]['status'], 'approved')
        self.assertEqual(self.signed_in_as(), OWNER)
        self.assertEqual(self.client.get('/coordinator').status_code, 200)

    def test_new_coordinator_waits_for_owner_approval(self):
        self.register('helper@example.com', 'Helper')
        self.assertEqual(self.db.rows['coordinators'][0]['status'], 'pending')
        self.assertIsNone(self.signed_in_as())
        self.login('helper@example.com')
        self.assertIsNone(self.signed_in_as())
        self.assertTrue(self.client.get('/coordinator').headers['Location'].endswith('/coordinator/signin'))

    def test_owner_approves_then_removes_a_coordinator(self):
        self.register('helper@example.com', 'Helper')
        helper_id = self.db.rows['coordinators'][0]['id'] = 7
        self.register(OWNER, 'Owner')
        self.db.rows['coordinators'][1]['id'] = 1
        self.assertIn(b'Helper', self.client.get('/coordinator/coordinators').data)
        self.post(f'/coordinator/coordinators/{helper_id}/approve')
        self.assertEqual(self.db.rows['coordinators'][0]['status'], 'approved')
        self.assertEqual(self.db.rows['coordinators'][0]['reviewed_by'], OWNER)
        self.client.get('/coordinator/signout')
        self.login('helper@example.com')
        self.assertEqual(self.client.get('/coordinator').status_code, 200)
        # Helpers are not owners, so they cannot approve or remove anyone.
        self.assertEqual(self.post(f'/coordinator/coordinators/{helper_id}/reject').status_code, 403)
        self.db.rows['coordinators'][0]['status'] = 'rejected'
        response = self.client.get('/coordinator')
        self.assertTrue(response.headers['Location'].endswith('/coordinator/signin'))

    def test_owner_account_cannot_be_rejected(self):
        self.register(OWNER, 'Owner')
        self.db.rows['coordinators'][0]['id'] = 1
        self.post('/coordinator/coordinators/1/reject')
        self.assertEqual(self.db.rows['coordinators'][0]['status'], 'approved')

    def test_competitors_cannot_open_coordinator_pages(self):
        with self.client.session_transaction() as session:
            session['user_email'], session['user_name'] = 'a@example.com', 'Team A'
        for path in ('/coordinator', '/coordinator/tables/users', '/coordinator/submissions'):
            with self.subTest(path=path):
                self.assertTrue(self.client.get(path).headers['Location'].endswith('/dashboard'))

    def test_breakdown_pages(self):
        self.register(OWNER, 'Owner')
        overview = self.client.get('/coordinator').data
        self.assertIn(b'Team A', overview)
        scoreboard = self.client.get('/coordinator/scoreboard').data
        self.assertIn(b'Team B', scoreboard)        # teams with no points still appear
        self.assertIn(b'<b>25</b>', scoreboard)      # 10 beginner + 15 intermediate
        self.assertIn(b'cell-solved', scoreboard)
        questions = self.client.get('/coordinator/questions').data
        self.assertIn(b'Vowels', questions)
        team = self.client.get('/coordinator/participants/Team A').data
        self.assertIn(b'print(65)', team)
        submissions = self.client.get('/coordinator/submissions?result=ai').data
        self.assertIn(b'print(1)', submissions)
        self.assertNotIn(b'print(65)', submissions)

    def test_tables_hide_password_hashes(self):
        self.register(OWNER, 'Owner')
        self.assertEqual(self.client.get('/coordinator/tables').status_code, 200)
        page = self.client.get('/coordinator/tables/users').data
        self.assertIn(b'a@example.com', page)
        self.assertNotIn(b'SECRET-HASH', page)
        self.assertNotIn(b'password_hash', page)
        exported = self.client.get('/coordinator/tables/users.csv').data
        self.assertNotIn(b'SECRET-HASH', exported)
        self.assertNotIn(b'password_hash', self.client.get('/coordinator/tables/coordinators.csv').data)
        self.assertEqual(self.client.get('/coordinator/tables/pg_shadow').status_code, 404)

    def test_csv_export_neutralises_formulas(self):
        self.register(OWNER, 'Owner')
        exported = self.client.get('/coordinator/tables/competition_submissions_2026.csv').data
        self.assertIn(b"'=SUM(A1)", exported)


if __name__ == '__main__':
    unittest.main()
