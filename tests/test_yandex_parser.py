
import sys
from pathlib import Path

# Add the project root to the Python path
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

import asyncio
import unittest
from unittest.mock import MagicMock, patch

from yandex_parser.selenium import SeleniumAfishaParser

class TestYandexParser(unittest.TestCase):
    @patch('selenium.webdriver.remote.webelement.WebElement')
    @patch('selenium.webdriver.remote.webdriver.WebDriver')
    def test_close_popups_async(self, mock_driver, mock_element):
        # Arrange
        parser = SeleniumAfishaParser()
        parser.driver = mock_driver

        # Mock the find_element method to return a mock element
        mock_driver.find_element.return_value = mock_element

        # Act
        asyncio.run(parser._close_popups_async())

        # Assert
        # Verify that the click method was called on the mock element
        mock_element.click.assert_called_once()

if __name__ == '__main__':
    unittest.main()
