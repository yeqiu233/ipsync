import importlib.util
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

spec=importlib.util.spec_from_file_location('ipsync_agent',Path(__file__).resolve().parents[1]/'agent'/'ipsync-agent.py')
agent=importlib.util.module_from_spec(spec);spec.loader.exec_module(agent)

class AgentTests(unittest.TestCase):
    def test_peer_configuration_is_explicit_and_uncompressed(self):
        root=ET.fromstring('<configuration><gui/><options/><device id="local" compression="always"/></configuration>')
        agent.harden(root,'tcp://0.0.0.0:22001')
        peer='-'.join(['AAAAAAA']*8)
        agent.add_peer(root,'local',peer,'tcp://100.64.0.2:22001','peer')
        self.assertEqual(root.find('gui').get('enabled'),'false')
        self.assertEqual(root.findtext('options/globalAnnounceEnabled'),'false')
        self.assertEqual(root.findtext('options/relaysEnabled'),'false')
        self.assertTrue(all(d.get('compression')=='never' for d in root.findall('device')))
        self.assertEqual(root.findall('device')[-1].findtext('autoAcceptFolders'),'false')
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp).resolve()
            agent.add_folder(root,'local','share',directory,[peer])
            folder=root.find('folder')
            self.assertEqual(folder.get('type'),'sendreceive')
            self.assertEqual(folder.get('ignorePerms'),'true')
            self.assertEqual(folder.find('versioning').get('type'),'simple')
            self.assertEqual([x.get('id') for x in folder.findall('device')],['local',peer])
            with self.assertRaises(ValueError):agent.add_folder(root,'local','duplicate',directory,[peer])
    def test_untrusted_ids_and_addresses_are_rejected(self):
        root=ET.Element('configuration')
        for addr in ('http://host:22001','tcp://user@host:22001','tcp://host:22001/path','tcp://host'):
            with self.assertRaises(ValueError):agent.address(addr)
        with self.assertRaises(ValueError):agent.add_peer(root,'local','bad','tcp://host:22001','bad')
