"""Builds invented phones: an Android folder and iPhone backups (plain and encrypted). No real data."""
import hashlib, os, plistlib, sqlite3, struct, subprocess, sys, uuid
from pathlib import Path
from Crypto.Cipher import AES

JPG = b"\xff\xd8\xff\xe0" + b"photo" * 50 + b"\xff\xd9"
KEY = "ab" * 32

def put(p, data=JPG):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data); return p

def sql(path, script):
    Path(path).unlink(missing_ok=True)
    db = sqlite3.connect(path); db.executescript(script); db.commit(); db.close(); return path

WA = """
CREATE TABLE jid(_id INTEGER PRIMARY KEY,user,server,raw_string,type);
CREATE TABLE chat(_id INTEGER PRIMARY KEY,jid_row_id,subject,hidden);
CREATE TABLE message(_id INTEGER PRIMARY KEY,chat_row_id,from_me,key_id,sender_jid_row_id,status,broadcast,timestamp,received_timestamp,message_type,text_data,sort_id);
CREATE TABLE message_quoted(message_row_id,key_id,text_data); CREATE TABLE message_location(message_row_id,latitude,longitude);
CREATE TABLE message_media(message_row_id,chat_row_id,file_path,message_url,mime_type,media_key,file_hash,media_caption);
CREATE TABLE message_thumbnail(message_row_id,thumbnail); CREATE TABLE message_future(message_row_id,version);
CREATE TABLE missed_call_logs(message_row_id,video_call); CREATE TABLE message_system(message_row_id,action_type);
CREATE TABLE message_system_group(message_row_id,is_me_joined); CREATE TABLE message_system_number_change(message_row_id,old_jid_row_id,new_jid_row_id);
CREATE TABLE receipt_user(message_row_id,receipt_timestamp,read_timestamp,played_timestamp);
CREATE TABLE jid_map(lid_row_id,jid_row_id); CREATE TABLE media_hash_thumbnail(media_hash,thumbnail); CREATE TABLE message_vcard(message_row_id,vcard);
CREATE TABLE call_log(_id,jid_row_id,from_me,call_id,timestamp,video_call,duration,call_result,bytes_transferred);
INSERT INTO jid VALUES(1,'923001234567','s.whatsapp.net','923001234567@s.whatsapp.net',0);
INSERT INTO chat VALUES(1,1,NULL,0);
INSERT INTO message VALUES(1,1,0,'K1',0,0,0,1766400000000,1766400000000,0,'Hello from Ali',1);
INSERT INTO message VALUES(3,1,1,'K3',0,0,0,1766400200000,0,1,NULL,3);
INSERT INTO message_media VALUES(3,1,'Media/WhatsApp Images/IMG1.jpg',NULL,'image/jpeg',NULL,NULL,NULL);
"""

def android(root):
    s = root / "sdcard"
    put(s / "DCIM/Camera/IMG:1?.jpg"); put(s / "DCIM/Camera/.trashed-1769000000-beach.jpg", JPG + b"1")
    put(s / "Pictures/.thumbnails/10.jpg", JPG + b"2"); put(s / "Pictures/.thumbnails/99.jpg", JPG + b"3")
    put(s / "Download/hidden_photo", JPG + b"4"); put(s / "Download/CON.txt", b"x"); put(s / "Download/locked.bin", b"z")
    put(s / "Download/اردو.txt", "سلام".encode()); put(s / ("Download/" + "L" * 230 + ".txt"), b"long")
    put(root / "card/old.png", b"\x89PNG\r\n\x1a\n" + b"0" * 2000000)
    w = s / "Android/media/com.whatsapp/WhatsApp"
    put(w / "Media/WhatsApp Images/IMG1.jpg", JPG + b"5"); (w / "Databases").mkdir(parents=True); (w / "Backups").mkdir()
    old = WA + "INSERT INTO message VALUES(2,1,0,'K2',0,0,0,1766400100000,1766400100000,0,'I will delete this',2);"
    names = "CREATE TABLE wa_contacts(jid,display_name,wa_name,status);INSERT INTO wa_contacts VALUES('923001234567@s.whatsapp.net','Ali Khan',NULL,NULL);"
    for script, target, t in ((WA, w / "Databases/msgstore.db.crypt15", 1766500000), (names, w / "Backups/wa.db.crypt15", 1766500000),
                              (old, w / "Databases/msgstore-2025-12-22.1.db.crypt15", 1766400500)):
        db = sql(root / "t.db", script)
        subprocess.run(["waencrypt", KEY, db, target], check=True, capture_output=True)
        if target.name.startswith("wa.db"):            # contact files have a header one byte shorter
            raw = target.read_bytes(); target.write_bytes(raw[:1] + raw[2:])
        os.utime(target, (t, t))

def wrap(kek, key):                                # RFC 3394
    a, r, ecb = b"\xa6" * 8, [key[i:i + 8] for i in range(0, len(key), 8)], AES.new(kek, AES.MODE_ECB)
    for j in range(6):
        for i in range(len(r)):
            b = ecb.encrypt(a + r[i]); a = struct.pack(">Q", struct.unpack(">Q", b[:8])[0] ^ (len(r) * j + i + 1)); r[i] = b[8:]
    return a + b"".join(r)

def iphone(root, password=None):
    t = root.parent / (root.name + "_src"); t.mkdir(parents=True)
    att = b"\x04\x0bstreamtyped NSString\x01\x94\x84\x01+" + bytes([13]) + b"Deleted hello" + b"\x86\x84"
    sms = sql(t / "a", "CREATE TABLE handle(ROWID INTEGER PRIMARY KEY,id);CREATE TABLE message(ROWID INTEGER PRIMARY KEY,text,attributedBody,handle_id,date,is_from_me,service);"
              "CREATE TABLE chat_recoverable_message_join(chat_id,message_id,delete_date);INSERT INTO handle VALUES(1,'+92300');"
              "INSERT INTO message VALUES(1,'Hi',NULL,1,788000000000000000,0,'iMessage');INSERT INTO chat_recoverable_message_join VALUES(1,2,788000200000000000);"
              f"INSERT INTO message VALUES(2,NULL,x'{att.hex()}',1,788000100000000000,1,'SMS');")
    calls = sql(t / "b", "CREATE TABLE ZCALLRECORD(ZDATE,ZADDRESS,ZORIGINATED,ZANSWERED,ZDURATION,ZNAME);INSERT INTO ZCALLRECORD VALUES(788000000.5,x'2b3932',0,0,0,'Ali');")
    book = sql(t / "c", "CREATE TABLE ABPerson(ROWID INTEGER PRIMARY KEY,First,Last);CREATE TABLE ABMultiValue(record_id,property,value);INSERT INTO ABPerson VALUES(1,'Ali',NULL);INSERT INTO ABMultiValue VALUES(1,3,'+92300');")
    photos = sql(t / "d", "CREATE TABLE ZASSET(ZDIRECTORY,ZFILENAME,ZTRASHEDSTATE,ZTRASHEDDATE);INSERT INTO ZASSET VALUES('DCIM/100APPLE','IMG_1.JPG',0,NULL),('DCIM/100APPLE','IMG_2.JPG',1,788000000);")
    chat = sql(t / "e", (Path(__file__).parent / "whatsapp_ios.sql").read_text())
    wa = "AppDomainGroup-group.net.whatsapp.WhatsApp.shared"
    files = [("HomeDomain", "Library/SMS/sms.db", sms.read_bytes()), ("AppDomain-x", "Documents/empty", b""),
             ("HomeDomain", "Library/AddressBook/AddressBook.sqlitedb", book.read_bytes()),
             ("CameraRollDomain", "Media/PhotoData/Photos.sqlite", photos.read_bytes()),
             ("CameraRollDomain", "Media/DCIM/100APPLE/IMG_1.JPG", JPG), ("CameraRollDomain", "Media/DCIM/100APPLE/IMG_2.JPG", JPG + b"9"),
             (wa, "ChatStorage.sqlite", chat.read_bytes()), (wa, "Message/Media/a/pic.jpg", JPG + b"w")]
    if password:
        files.append(("HomeDomain", "Library/CallHistoryDB/CallHistory.storedata", calls.read_bytes()))
    root.mkdir(parents=True); classkey = b"C" * 32; pad = lambda d: d + bytes([16 - len(d) % 16]) * (16 - len(d) % 16)
    enc = lambda k, d: AES.new(k, AES.MODE_CBC, b"\0" * 16).encrypt(pad(d))
    db = sqlite3.connect(root / "Manifest.db"); db.execute("CREATE TABLE Files(fileID PRIMARY KEY,domain,relativePath,flags INTEGER,file BLOB)")
    for n, (dom, rel, data) in enumerate(files):
        fid = hashlib.sha1(f"{dom}-{rel}".encode()).hexdigest()
        objs = ["$null", {"Size": len(data), "LastModified": 1766000000, "ProtectionClass": 3, "RelativePath": plistlib.UID(2)}, rel]
        if password and data:
            fk = bytes([n + 1]) * 32
            objs[1]["EncryptionKey"] = plistlib.UID(3); objs.append({"NS.data": struct.pack("<I", 3) + wrap(classkey, fk)}); data = enc(fk, data)
        db.execute("INSERT INTO Files VALUES(?,?,?,1,?)", (fid, dom, rel, plistlib.dumps({"$version": 100000, "$archiver": "NSKeyedArchiver", "$top": {"root": plistlib.UID(1)}, "$objects": objs}, fmt=plistlib.FMT_BINARY)))
        put(root / fid[:2] / fid, data)
    db.commit(); db.close()
    m = {"IsEncrypted": bool(password), "Lockdown": {"DeviceName": "Test iPhone", "ProductType": "iPhone15,2", "ProductVersion": "18.1"}}
    if password:
        salt, dpsl = b"S" * 20, b"D" * 20
        kek = hashlib.pbkdf2_hmac("sha1", hashlib.pbkdf2_hmac("sha256", password.encode(), dpsl, 1000), salt, 1000, 32)
        tlv = lambda k, v: k + struct.pack(">I", len(v if isinstance(v, bytes) else b"1234")) + (v if isinstance(v, bytes) else struct.pack(">I", v))
        m["BackupKeyBag"] = b"".join(tlv(*x) for x in [(b"VERS", 3), (b"TYPE", 1), (b"UUID", uuid.uuid4().bytes), (b"HMCK", b"0" * 40), (b"WRAP", 1),
            (b"SALT", salt), (b"ITER", 1000), (b"DPWT", 1), (b"DPIC", 1000), (b"DPSL", dpsl),
            (b"UUID", uuid.uuid4().bytes), (b"CLAS", 3), (b"WRAP", 2), (b"KTYP", 0), (b"WPKY", wrap(kek, classkey))])
        m["ManifestKey"] = struct.pack("<I", 3) + wrap(classkey, b"M" * 32)
        put(root / "Manifest.db", enc(b"M" * 32, (root / "Manifest.db").read_bytes()))
    put(root / "Manifest.plist", plistlib.dumps(m, fmt=plistlib.FMT_BINARY))
