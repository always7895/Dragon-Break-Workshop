"""Strict recorded FOMOD choices may ignore only demonstrably advisory type uncertainty."""
import tempfile
import unittest
from pathlib import Path

from mo2fixture import modops


UNKNOWN = '<fileDependency file="Unknown.esp" state="Active"/>'


def dynamic(default='<defaultType name="Optional"/>', types='<type name="Recommended"/>', later=''):
    return ('<dependencyType>' + default + '<patterns><pattern><dependencies>' + UNKNOWN
            + '</dependencies>' + types + '</pattern>' + later + '</patterns></dependencyType>')


def option(name='A', descriptor=None, extra='', attributes='', destination=''):
    descriptor = dynamic() if descriptor is None else descriptor
    return (f'<plugin name="{name}"><files><folder source="{name.lower()}" destination="{destination}" '
            f'priority="7" {attributes}/></files>{extra}<typeDescriptor>{descriptor}</typeDescriptor></plugin>')


def xml(options, kind='SelectAny', module='', visible='', tail=''):
    return (f'<config>{module}<installSteps order="Explicit"><installStep name="Step">{visible}'
            '<optionalFileGroups order="Explicit">' + f'<group name="Group" type="{kind}">'
            f'<plugins order="Explicit">{options}</plugins></group></optionalFileGroups></installStep>'
            f'</installSteps>{tail}</config>')


class AdvisoryTypeTests(unittest.TestCase):
    def run_plan(self, text, choices=('A',), mode='strict'):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'fomod').mkdir()
            (root / 'fomod/ModuleConfig.xml').write_text(text, encoding='utf-8')
            for name in ('a', 'b', 'c'):
                (root / name).mkdir()
                (root / name / 'asset.txt').write_text(name, encoding='utf-8')
            answers = [f'Step / Group / {name}' for name in choices]
            if mode == 'ni':
                return {'/'.join(parts): path.read_bytes() for parts, path in modops.ni_fomod(root, answers, '1.7.104')}
            prefs = {'strict': mode == 'strict', 'recorded': answers, 'runtime': '1.7.104'}
            return modops.fomod_plan(root, [], prefs)

    def blocked(self, text, choices=('A',), code='FOMOD_AMBIGUOUS', mode='strict'):
        with self.assertRaises(modops.ModopsError) as caught:
            self.run_plan(text, choices, mode)
        self.assertEqual(caught.exception.code, code)

    def test_explicit_selected_and_none_preserve_exact_copies_and_priorities(self):
        plan = self.run_plan(xml(option()))
        self.assertEqual(plan[0], ['Step / Group / A'])
        self.assertEqual(plan[1], [('folder', 'a', '')])
        self.assertEqual(plan.priorities, ['7'])
        omitted = self.run_plan(xml(option()), ('(none)',))
        self.assertEqual(omitted[1], [])
        self.assertEqual(omitted.priorities, [])
        self.assertEqual(self.run_plan(xml(option()), mode='ni'), {'asset.txt': b'a'})
        self.assertEqual(self.run_plan(xml(option()), ('(none)',), 'ni'), {})

    def test_only_existing_missing_type_defaults_are_advisory(self):
        for default in ('', '<defaultType/>', '<defaultType name="Optional"/>'):
            for typ in ('', '<type/>', '<type name="Optional"/>', '<type name="Recommended"/>'):
                with self.subTest(default=default, typ=typ):
                    self.assertEqual(self.run_plan(xml(option(descriptor=dynamic(default, typ))))[1], [('folder', 'a', '')])

    def test_all_restrictive_or_unknown_alternatives_remain_blocked(self):
        for value in ('Required', 'NotUsable', 'CouldBeUsable', 'Future', '', ' ', 'optional', 'Optional '):
            for choices in (('A',), ('(none)',)):
                for descriptor in (dynamic(types=f'<type name="{value}"/>'),
                                   dynamic(default=f'<defaultType name="{value}"/>'),
                                   dynamic(later='<pattern><dependencies><flagDependency flag="absent" value="yes"/>'
                                           f'</dependencies><type name="{value}"/></pattern>')):
                    with self.subTest(value=value, choices=choices, descriptor=descriptor):
                        self.blocked(xml(option(descriptor=descriptor)), choices)

    def test_duplicate_or_nested_declarations_are_not_hidden(self):
        descriptors = [
            dynamic(default='<defaultType name="Optional"/><defaultType name="Required"/>'),
            dynamic(types='<type name="Recommended"/><type name="NotUsable"/>'),
            dynamic().replace('</dependencies>', '<type name="Required"/></dependencies>'),
            dynamic().replace('</dependencies>', '<pattern><type name="Required"/></pattern></dependencies>'),
            dynamic().replace('</dependencies>', '<defaultType name="Required"/></dependencies>'),
            dynamic().replace('</patterns>', '</patterns><patterns/>'),
            dynamic().replace('</pattern>', '<unsupported/></pattern>'),
            dynamic(types='<type name="Recommended" unexpected="yes"/>'),
            dynamic(types='<type name="Recommended">meaningful text</type>'),
            dynamic(types='<type name="Recommended"><type name="Required"/></type>'),
            dynamic() + '<dependencyType/>',
        ]
        for descriptor in descriptors:
            with self.subTest(descriptor=descriptor):
                self.blocked(xml(option(descriptor=descriptor)))
        duplicate = option().replace('</plugin>', '<typeDescriptor><type name="Required"/></typeDescriptor></plugin>')
        self.blocked(xml(duplicate))

    def test_flag_writes_anywhere_keep_original_ambiguity(self):
        for wrapper in ('<conditionFlags>{}</conditionFlags>', '{}', '<unrelated>{}</unrelated>'):
            for restrictive, choices in (('Required', ('A',)), ('NotUsable', ('A', 'B'))):
                flag = wrapper.format('<flag name="f">yes</flag>')
                btype = ('<dependencyType><defaultType name="Optional"/><patterns><pattern><dependencies>'
                         '<flagDependency flag="f" value="yes"/></dependencies>'
                         f'<type name="{restrictive}"/></pattern></patterns></dependencyType>')
                with self.subTest(wrapper=wrapper, restrictive=restrictive):
                    self.blocked(xml(option(extra=flag) + option('B', btype)), choices)
                    # A separate determinate selected option can write the same flag.
                    self.blocked(xml(option() + option('B', btype) + option('C', '<type name="Optional"/>', flag)),
                                 choices + ('C',))
        for extra in ('<conditionFlags/>', '<flag name="f">yes</flag>'):
            self.blocked(xml(option() + option('B', '<type name="Optional"/>', extra)), ('A',))
            self.blocked(xml(option(), tail='<unreachable>' + extra + '</unreachable>'))

    def test_known_flag_bearing_installer_does_not_need_fallback(self):
        known = option(descriptor='<type name="Required"/>', extra='<conditionFlags><flag name="f">yes</flag></conditionFlags>')
        self.assertEqual(self.run_plan(xml(known))[0], ['Step / Group / A'])

    def test_existing_group_cardinalities_are_unchanged(self):
        for kind in ('SelectAny', 'SelectExactlyOne', 'SelectAtMostOne', 'SelectAtLeastOne', 'SelectAll'):
            with self.subTest(kind=kind):
                self.assertEqual(self.run_plan(xml(option(), kind))[1], [('folder', 'a', '')])
        for kind in ('SelectExactlyOne', 'SelectAtLeastOne', 'SelectAll'):
            self.blocked(xml(option(), kind), ('(none)',), 'FOMOD_CHOICE_INVALID')
        for kind in ('SelectExactlyOne', 'SelectAtMostOne'):
            self.blocked(xml(option() + option('B'), kind), ('A', 'B'), 'FOMOD_CHOICE_INVALID')
        all_options = xml(option() + option('B'), 'SelectAll')
        self.assertEqual(len(self.run_plan(all_options, ())[1]), 2)
        self.assertEqual(len(self.run_plan(all_options, ('A', 'B'))[1]), 2)
        self.blocked(all_options, ('A',), 'FOMOD_CHOICE_INVALID')
        self.blocked(xml(option()), (), 'FOMOD_CHOICE_MISSING')
        self.blocked(xml(option()), ('stale',), 'FOMOD_CHOICE_STALE')

    def test_known_required_and_forbidden_types_still_enforce(self):
        self.blocked(xml(option(descriptor='<type name="Required"/>')), ('(none)',), 'FOMOD_CHOICE_INVALID')
        self.blocked(xml(option(descriptor='<type name="NotUsable"/>')), ('A',), 'FOMOD_CHOICE_INVALID')

    def test_unknown_module_visibility_and_conditional_files_still_block(self):
        cases = [xml(option(), module='<moduleDependencies>' + UNKNOWN + '</moduleDependencies>'),
                 xml(option(), visible='<visible>' + UNKNOWN + '</visible>'),
                 xml(option(), tail='<conditionalFileInstalls><patterns><pattern><dependencies>' + UNKNOWN
                     + '</dependencies><files><folder source="b" destination=""/></files></pattern>'
                     '</patterns></conditionalFileInstalls>')]
        for text in cases:
            with self.subTest(text=text):
                self.blocked(text)
                self.blocked(text, code='INSTALL_FOMOD_AMBIGUOUS', mode='ni')

    def test_native_installer_unmodelled_file_attributes_still_block(self):
        for attribute in ('alwaysInstall', 'installIfUsable'):
            for choices in (('A',), ('(none)',)):
                with self.subTest(attribute=attribute, choices=choices):
                    self.blocked(xml(option(attributes=f'{attribute}="true"')), choices,
                                 'INSTALL_FOMOD_UNMODELLED', 'ni')

    def test_copy_overlap_and_unsafe_destination_still_block(self):
        self.blocked(xml(option() + option('B')), ('A', 'B'), 'INSTALL_FOMOD_OVERLAP', 'ni')
        with self.assertRaises(modops.ModopsError) as caught:
            self.run_plan(xml(option(destination='../escape')), mode='ni')
        self.assertEqual(caught.exception.code, 'INSTALL_ARCHIVE_UNSAFE')

    def test_legacy_unknown_and_recorded_shortcut_behaviors_are_unchanged(self):
        self.blocked(xml(option()), (), mode='legacy')
        self.assertEqual(self.run_plan(xml(option()), mode='legacy')[1], [('folder', 'a', '')])


if __name__ == '__main__':
    unittest.main()
