import importlib
import json
import os
import sys
import tempfile
from unittest.mock import Mock, patch

import gradio as gr
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app  # noqa: E402
from app import (
    cached_examples_to_outputs,
    check_key,
    clear,
    display_cached_examples,
    display_html,
    extract_html_code,
    get_html_content,
    prepare_html_content,
)


class TestDataProcessing:
    """Test data importing, processing and filtering functions"""

    def test_extract_html_code_valid_input(self):
        """Test HTML code extraction from valid input"""
        input_text = """
        Some text before
        ```html
        <html><body><h1>Hello World</h1></body></html>
        ```
        Some text after
        """
        expected = "\n        <html><body><h1>Hello World</h1></body></html>\n        "
        result = extract_html_code(input_text)
        assert result == expected

    def test_extract_html_code_multiline(self):
        """Test HTML extraction with complex multiline content"""
        input_text = """```html
<!DOCTYPE html>
<html>
<head>
    <title>Test</title>
</head>
<body>
    <div class="container">
        <h1>Title</h1>
        <p>Paragraph</p>
    </div>
</body>
</html>
```"""
        result = extract_html_code(input_text)
        assert "<!DOCTYPE html>" in result
        assert "<title>Test</title>" in result
        assert '<div class="container">' in result

    def test_extract_html_code_invalid_input(self):
        """Test HTML extraction with invalid input - now expects ValueError"""
        input_text = "No HTML code blocks here"
        with pytest.raises(ValueError, match="No HTML code block found"):
            extract_html_code(input_text)

    def test_extract_html_code_empty_html_block(self):
        """Test HTML extraction with empty HTML block"""
        input_text = "```html\n```"
        result = extract_html_code(input_text)
        assert result == "\n"


class TestFileOperations:
    """Test file reading and processing functions"""

    def test_get_html_content_existing_file(self):
        """Test reading HTML content from existing file"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False) as tmp:
            test_content = "<html><body>Test Content</body></html>"
            tmp.write(test_content)
            tmp_path = tmp.name

        try:
            result = get_html_content(tmp_path)
            assert result == test_content
        finally:
            os.unlink(tmp_path)

    def test_get_html_content_nonexistent_file(self):
        """Test reading HTML content from non-existent file"""
        result = get_html_content("nonexistent_file.html")
        assert "Error: HTML file not found" in result
        assert "<p>" in result  # Should return HTML error message

    def test_get_html_content_unicode_content(self):
        """Test reading HTML content with unicode characters"""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".html", delete=False, encoding="utf-8"
        ) as tmp:
            test_content = (
                "<html><body>Test with émojis 🚀 and ñ characters</body></html>"
            )
            tmp.write(test_content)
            tmp_path = tmp.name

        try:
            result = get_html_content(tmp_path)
            assert result == test_content
            assert "🚀" in result
            assert "ñ" in result
        finally:
            os.unlink(tmp_path)


class TestHTMLProcessing:
    """Test HTML content preparation and processing"""

    def test_prepare_html_content_basic(self):
        """Test basic HTML content preparation for iframe"""
        html_input = "<html><body><h1>Test</h1></body></html>"
        result = prepare_html_content(html_input)

        assert "<iframe" in result
        assert "srcdoc=" in result
        assert "sandbox=" in result
        # Don't test for &quot; since simple HTML without quotes won't have them

    def test_prepare_html_content_with_quotes(self):
        """Test HTML content preparation with various quote types"""
        html_input = '<div class="test" id=\'single\'>Content with "quotes"</div>'
        result = prepare_html_content(html_input)

        assert "&quot;" in result
        assert "class=&quot;test&quot;" in result

    def test_prepare_html_content_empty(self):
        """Test HTML content preparation with empty input"""
        result = prepare_html_content("")
        assert "<iframe" in result
        assert 'srcdoc=""' in result

    @pytest.mark.parametrize(
        "html_input",
        [
            "<pre><code>&lt;div class=&quot;card&quot;&gt;</code></pre>",
            "<p>Tom &amp; Jerry &copy; 2024</p>",
            "<button onclick=\"alert(&quot;hi&quot;)\">Click</button>",
            "<p title='single'>It's \"quoted\" & <b>bold</b></p>",
        ],
    )
    def test_prepare_html_content_srcdoc_round_trip(self, html_input):
        """The browser must get back exactly the generated HTML from srcdoc"""
        from html.parser import HTMLParser

        class SrcdocParser(HTMLParser):
            srcdoc = None

            def handle_starttag(self, tag, attrs):
                if tag == "iframe":
                    self.srcdoc = dict(attrs)["srcdoc"]

        parser = SrcdocParser()
        parser.feed(prepare_html_content(html_input))
        assert parser.srcdoc == html_input

    def test_prepare_html_content_isolates_generated_page(self):
        """The generated page runs its scripts in an opaque origin, away from the app"""
        from html.parser import HTMLParser

        class SandboxParser(HTMLParser):
            sandbox = None

            def handle_starttag(self, tag, attrs):
                if tag == "iframe":
                    self.sandbox = dict(attrs)["sandbox"].split()

        parser = SandboxParser()
        parser.feed(prepare_html_content("<script>parent.document</script>"))
        assert "allow-scripts" in parser.sandbox
        # allow-scripts with allow-same-origin would let the page read the API key
        # field of the app around it; top navigation would let it leave the app.
        assert "allow-same-origin" not in parser.sandbox
        assert not any(t.startswith("allow-top-navigation") for t in parser.sandbox)


class TestExampleHandling:
    """Test cached examples and display functions"""

    def test_display_cached_examples_valid_input(self):
        """Test displaying cached examples with valid input"""
        test_input = "/path/to/screenshot_notion.png"
        result = display_cached_examples(test_input)

        assert isinstance(result, list)
        assert len(result) == 2  # Should return [html_content, raw_code]
        assert cached_examples_to_outputs["screenshot_notion.png"] == result

    def test_display_cached_examples_hf_input(self):
        """Test displaying cached examples with HF screenshot"""
        test_input = "/some/path/screenshot_hf.png"
        result = display_cached_examples(test_input)

        assert isinstance(result, list)
        assert len(result) == 2
        assert cached_examples_to_outputs["screenshot_hf.png"] == result

    def test_cached_examples_structure(self):
        """Test that cached examples have correct structure"""
        for key, value in cached_examples_to_outputs.items():
            assert isinstance(value, list)
            assert len(value) == 2
            assert isinstance(value[0], str)  # HTML content
            assert isinstance(value[1], str)  # Raw code
            assert "<iframe" in value[0]  # Should be prepared HTML
            assert "<!DOCTYPE html>" in value[1]  # Should be raw HTML


class TestUIFunctions:
    """Test UI helper functions"""

    def test_clear_function(self):
        """Test clear function returns correct Gradio components"""
        mock_html = Mock()
        mock_code = Mock()

        result = clear(mock_html, mock_code)

        assert len(result) == 2
        # Should return new Gradio components with empty values
        assert hasattr(result[0], "value") or isinstance(result[0], gr.HTML)
        assert hasattr(result[1], "value") or isinstance(result[1], gr.Code)


class TestAPIValidation:
    """Test API key validation and external service interactions"""

    @patch("app.genai.configure")
    @patch("app.genai.get_model")
    @patch("app.gr.Success")
    def test_check_key_valid_api_key(
        self, mock_success, mock_get_model, mock_configure
    ):
        """A valid key returns the Code and Tabs components."""
        with (
            patch("app.gr.Code", return_value=Mock(spec=gr.Code)),
            patch("app.gr.Tabs", return_value=Mock(spec=gr.Tabs)),
        ):
            result = check_key("valid_api_key", "gemini-flash-latest")

        assert len(result) == 2
        mock_configure.assert_called_once_with(api_key="valid_api_key")
        mock_get_model.assert_called_once_with("models/gemini-flash-latest")

    @pytest.mark.parametrize("model_name", app.supported_models)
    @patch("app.genai.configure")
    @patch("app.genai.get_model")
    @patch("app.gr.Success")
    def test_check_key_uses_selected_model(
        self, mock_success, mock_get_model, mock_configure, model_name
    ):
        """The key is checked against the model chosen in the dropdown, not a fixed one."""
        with patch("app.gr.Code"), patch("app.gr.Tabs"):
            check_key("valid_api_key", model_name)

        mock_get_model.assert_called_once_with(
            "models/" + model_name.removeprefix("models/")
        )

    def test_supported_models_are_aliases(self):
        """Dated preview ids get shut down; the dropdown only offers -latest aliases."""
        assert app.supported_models
        assert all(m.endswith("-latest") for m in app.supported_models)

    def test_check_key_empty_api_key(self):
        """Test API key validation with empty key"""
        with (
            patch("app.api_key", ""),
            pytest.raises(gr.Error, match="Gemini API Key is empty"),
        ):
            check_key("", "test_model")

    @patch("app.genai.configure")
    @patch("app.genai.get_model")
    @patch("app.gr.Success")
    def test_check_key_falls_back_to_server_key(
        self, mock_success, mock_get_model, mock_configure
    ):
        """An empty key box uses the key set on the server; a typed key wins."""
        with (
            patch("app.api_key", "server-key"),
            patch("app.gr.Code"),
            patch("app.gr.Tabs"),
        ):
            check_key("", "gemini-flash-latest")
            mock_configure.assert_called_with(api_key="server-key")
            check_key("  user-key ", "gemini-flash-latest")
            mock_configure.assert_called_with(api_key="user-key")

    def test_server_key_is_not_sent_to_the_page(self, monkeypatch):
        """GOOGLE_API_KEY must not appear in the config Gradio sends to browsers."""
        monkeypatch.setenv("GOOGLE_API_KEY", "server-secret-123")
        try:
            module = importlib.reload(app)
            assert module.api_key == "server-secret-123"
            assert module.gemini_api_key.value == ""
            assert "server-secret-123" not in json.dumps(
                module.demo.get_config_file(), default=str
            )
        finally:
            monkeypatch.delenv("GOOGLE_API_KEY")
            importlib.reload(app)

    @patch("app.genai")
    def test_check_key_invalid_api_key(self, mock_genai):
        """Test API key validation with invalid key - using proper API structure"""
        mock_genai.configure = Mock()
        mock_genai.get_model = Mock(side_effect=Exception("API key not valid"))

        with pytest.raises(gr.Error, match="Gemini API Key is invalid"):
            check_key("invalid_key", "test_model")


class TestGenerationFlow:
    """The Send button chain: key check, generation, rendering"""

    @patch("app.genai")
    def test_stream_code_without_screenshot(self, mock_genai):
        """No screenshot: a clear error, and nothing is sent to Gemini."""
        for missing in (None, ""):
            with pytest.raises(gr.Error, match="Upload a screenshot first"):
                next(app.stream_code(missing, "key", app.supported_models[0]))
        mock_genai.upload_file.assert_not_called()
        mock_genai.GenerativeModel.assert_not_called()

    def test_send_chain_stops_after_a_failed_step(self):
        """Generation only runs after a valid key, rendering after a generation."""
        deps = {d["api_name"]: d for d in app.demo.config["dependencies"]}
        assert deps["stream_code"]["trigger_after"] == deps["check_key"]["id"]
        assert deps["stream_code"]["trigger_only_on_success"] is True
        assert deps["display_html"]["trigger_after"] == deps["stream_code"]["id"]
        assert deps["display_html"]["trigger_only_on_success"] is True


class TestDataValidation:
    """Test input validation and data sanitization"""

    def test_html_code_extraction_malformed_input(self):
        """Test HTML extraction with malformed markdown blocks - now expects ValueError."""

        # Test the one case that should work (empty content)
        result = extract_html_code("```html\n\n```")
        assert result == "\n\n"

        # Test cases that should fail
        invalid_cases = [
            "```html\nIncomplete block",  # No closing ```
            "```\nNo language specified\n```",  # No html language
        ]

        for test_input in invalid_cases:
            with pytest.raises(ValueError, match="No HTML code block found"):
                extract_html_code(test_input)

        # Test the case with multiple blocks (this actually succeeds due to greedy regex)
        multiple_blocks = "Multiple ```html\nFirst\n``` and ```html\nSecond\n``` blocks"
        result = extract_html_code(multiple_blocks)
        # The regex will match from first ```html to the last ``` greedily
        assert "\nFirst\n``` and ```html\nSecond\n" == result

    def test_file_path_validation(self):
        """Test file path validation and error handling - adjusted for actual behavior."""
        # Test with a definitely non-existent path
        result = get_html_content("definitely_nonexistent_file_12345.html")
        assert "Error: HTML file not found" in result

        # Test with invalid file extension
        result = get_html_content("invalid.exe")
        # This will either fail to read or return an error
        # Since get_html_content doesn't actually validate dangerous paths,
        # we just test that it handles non-existent files properly
        assert isinstance(result, str)

    def test_html_content_sanitization(self):
        """Test that HTML content is properly escaped in iframe"""
        dangerous_html = (
            """<script>alert("xss")</script><img src="x" onerror="alert('xss')">"""
        )

        result = prepare_html_content(dangerous_html)

        # Content should be escaped in srcdoc
        assert "&quot;" in result
        # Check that the dangerous content is escaped
        assert "alert(&quot;xss&quot;)" in result


class TestEdgeCases:
    """Test edge cases and boundary conditions"""

    def test_very_large_html_content(self):
        """Test handling of very large HTML content"""
        large_html = "<div>" + "x" * 10000 + "</div>"
        result = prepare_html_content(large_html)

        assert "<iframe" in result
        assert len(result) > len(large_html)  # Should include iframe wrapper

    def test_special_characters_in_html(self):
        """Test handling of special characters in HTML"""
        special_html = """<div>Testing: <>&"'</div><meta charset="utf-8">"""

        result = prepare_html_content(special_html)
        assert "&quot;" in result
        assert "<iframe" in result

    def test_display_html_with_invalid_output(self):
        """Test display_html function with invalid output - now expects ValueError"""
        invalid_outputs = [
            "",  # Empty string
            "No HTML blocks here",  # No markdown blocks
            "```\nNo language\n```",  # No HTML language
        ]

        for invalid_output in invalid_outputs:
            with pytest.raises(ValueError, match="No HTML code block found"):
                display_html(invalid_output)


@pytest.fixture
def sample_html_file():
    """Fixture to create a temporary HTML file for testing"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False) as tmp:
        tmp.write("<html><body><h1>Test</h1></body></html>")
        tmp_path = tmp.name

    yield tmp_path

    # Cleanup
    try:
        os.unlink(tmp_path)
    except OSError:
        pass


@pytest.fixture
def mock_gradio_components():
    """Fixture to provide mock Gradio components"""
    return {
        "html": Mock(spec=gr.HTML),
        "code": Mock(spec=gr.Code),
        "tabs": Mock(spec=gr.Tabs),
    }


# Integration tests
class TestIntegration:
    """Integration tests for component interactions"""

    def test_full_html_processing_pipeline(self, sample_html_file):
        """Test the complete HTML processing pipeline"""
        # Read file
        content = get_html_content(sample_html_file)
        assert "<h1>Test</h1>" in content

        # Prepare for iframe
        prepared = prepare_html_content(content)
        assert "<iframe" in prepared
        # Don't test for &quot; since simple HTML might not have quotes to escape

    @patch("app.genai.configure")
    @patch("app.genai.get_model")
    @patch("app.gr.Success")
    def test_api_integration_flow(self, mock_success, mock_get_model, mock_configure):
        """Key check with the default model, then the app is ready to generate."""
        with (
            patch("app.gr.Code", return_value=Mock(spec=gr.Code)),
            patch("app.gr.Tabs", return_value=Mock(spec=gr.Tabs)),
        ):
            result = check_key("valid_key", app.supported_models[0])

        assert len(result) == 2
        mock_configure.assert_called_once_with(api_key="valid_key")
        mock_get_model.assert_called_once_with(f"models/{app.supported_models[0]}")
        mock_success.assert_called_once()

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
