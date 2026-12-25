import sys
import xml.etree.ElementTree as ET

from guide import DEFAULT_MAX_DAYS, fetch_channel as _fetch_channel

# Separate lightweight module for DR TVA Live (rolling ~24h DRTV news stream).
# Kept separate from guide.py so apps can refresh tva.xml daily without
# re-downloading the large 90-channel guide.xml.

CHANNELS = [
    {
        'type': 'dr',
        'name': 'DR TVA Live',
        'xmltv_id': 'TVA.dr.dk',
        'dr_channel_id': '192099',
        'logo_url': (
            "https://prod95-static.dr-massive.com/api/shain/v1/dataservice/ResizeImage/$value"
            "?Format='png'&Quality=75&EntityType='Item'&EntityId='192099'&Width=512&Height=512"
            "&ImageId='16100144'&ResizeAction='fill'&HorizontalAlignment='center'&VerticalAlignment='top'"
        ),
    }
]


def fetch_channel(channel_config, max_days=DEFAULT_MAX_DAYS, retries=2):
    return _fetch_channel(channel_config, max_days=max_days, retries=retries)


def build_xmltv(programmes_by_channel):
    tv_element = ET.Element('tv')
    tv_element.set('generator-info-name', 'XMLTV-Extractor-DK-TVA-v3.0')

    for channel_config in CHANNELS:
        channel_element = ET.SubElement(tv_element, 'channel')
        channel_element.set('id', channel_config['xmltv_id'])
        display_name_element = ET.SubElement(channel_element, 'display-name')
        display_name_element.text = channel_config['name']
        display_name_element.set('lang', 'da')
        ET.SubElement(channel_element, 'icon', src=channel_config['logo_url'])

    for channel_config in CHANNELS:
        for xml_str in programmes_by_channel.get(channel_config['xmltv_id'], []):
            tv_element.append(ET.fromstring(xml_str))

    ET.indent(tv_element, space="  ")
    return ET.tostring(tv_element, encoding='utf-8', xml_declaration=True)


if __name__ == '__main__':
    out_path = sys.argv[1] if len(sys.argv) > 1 else 'tva.xml'
    progs = {ch['xmltv_id']: fetch_channel(ch) for ch in CHANNELS}
    xml_bytes = build_xmltv(progs)
    with open(out_path, 'wb') as f:
        f.write(xml_bytes)
    print(f"Wrote {out_path} ({len(xml_bytes)} bytes, {sum(len(v) for v in progs.values())} programmes)")
