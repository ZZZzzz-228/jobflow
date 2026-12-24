"""Salary extraction from free-form Telegram vacancy text."""

from app.engines.salary.extractor import SalaryRange, extract_salary

__all__ = ["SalaryRange", "extract_salary"]
