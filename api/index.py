"""
Vercel Serverless Entry Point
Routes all /api/* requests to the Flask application.
"""
import sys
import os

# Add the project root to Python path so backend module can be found
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import the Flask app — Vercel's Python runtime expects an `app` variable
from app import app
