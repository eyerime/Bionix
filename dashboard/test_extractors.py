from django.test import SimpleTestCase

from .extractors import _reflow


class ReflowTests(SimpleTestCase):
    def test_joins_hard_wrapped_lines(self):
        text = 'Lorem ipsum dolor sit amet, consectetur adipiscing\nelit. Nunc ac faucibus odio.'
        self.assertEqual(_reflow(text),
                         'Lorem ipsum dolor sit amet, consectetur adipiscing elit. Nunc ac faucibus odio.')

    def test_new_paragraph_after_sentence_end_and_capital(self):
        text = 'First paragraph ends here.\nSecond one starts here\nand continues.'
        self.assertEqual(_reflow(text),
                         'First paragraph ends here.\n\nSecond one starts here and continues.')

    def test_blank_line_is_a_paragraph_break(self):
        self.assertEqual(_reflow('one two\n\nthree four'), 'one two\n\nthree four')

    def test_private_use_bullets_become_real_bullets(self):
        text = 'Intro:\n\uf0b7 First item\n\uf0b7 Second item'
        self.assertEqual(_reflow(text), 'Intro:\n\n\u2022 First item\n\n\u2022 Second item')

    def test_stray_private_use_characters_are_removed(self):
        self.assertEqual(_reflow('a\uf0a7b'), 'ab')

    def test_hyphenated_line_break_is_rejoined(self):
        self.assertEqual(_reflow('an inter-\nnational study'), 'an international study')
