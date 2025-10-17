import requests
import time
import sqlite3
import os
from datetime import datetime
from flask import Flask
import threading

app = Flask(__name__)

TOKEN = "8475577873:AAG8IhNFtmAirrmkK3jCyYpGBG5iBprlgAQ"
URL = f"https://api.telegram.org/bot{TOKEN}/"

# PDF klasörü ve veritabanı
if not os.path.exists('pdf_files'):
    os.makedirs('pdf_files')

conn = sqlite3.connect('pdf_bot.db', check_same_thread=False)
c = conn.cursor()
c.execute('''CREATE TABLE IF NOT EXISTS pdfs
             (id INTEGER PRIMARY KEY, user_id INTEGER, file_name TEXT, 
              file_id TEXT, date TEXT, description TEXT)''')
conn.commit()

# Bekleyen PDF'ler için dictionary
pending_pdfs = {}

def telegram_bot():
    last_update_id = None
    while True:
        try:
            response = requests.get(URL + "getUpdates", 
                                  params={"offset": last_update_id, "timeout": 100})
            updates = response.json()
            
            if updates.get("result"):
                for update in updates["result"]:
                    chat_id = update["message"]["chat"]["id"]
                    user_id = update["message"]["from"]["id"]
                    user_name = update["message"]["from"].get("first_name", "Kullanıcı")
                    
                    # PDF DOSYASI KONTROLÜ
                    if 'document' in update['message']:
                        document = update['message']['document']
                        
                        if document.get('mime_type') == 'application/pdf':
                            file_id = document['file_id']
                            file_name = document.get('file_name', 'belirsiz.pdf')
                            
                            # Önce veritabanında var mı kontrol et
                            c.execute("SELECT id FROM pdfs WHERE user_id=? AND file_name=?", (user_id, file_name))
                            var_mi = c.fetchone()
                            
                            if var_mi:
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, 
                                                  "text": f"⚠️ Bu PDF zaten kayıtlı: {file_name}\n📋 /pdf_liste ile görebilirsin"})
                            else:
                                # Dosyayı indir ve geçici olarak sakla
                                file_info = requests.get(f'{URL}getFile?file_id={file_id}').json()
                                if file_info.get('result'):
                                    file_path = file_info['result']['file_path']
                                    file_url = f'https://api.telegram.org/file/bot{TOKEN}/{file_path}'
                                    
                                    response = requests.get(file_url)
                                    
                                    # Pending durumuna al
                                    pending_pdfs[user_id] = {
                                        'file_id': file_id,
                                        'file_name': file_name,
                                        'file_content': response.content,
                                        'date': datetime.now().strftime("%Y-%m-%d %H:%M")
                                    }
                                    
                                    requests.post(URL + "sendMessage", 
                                                json={"chat_id": chat_id, 
                                                      "text": f"📄 PDF alındı: {file_name}\n\n🔢 Numara Gir:\nÖrnek: 101, 205, vb."})
                    
                    # METİN MESAJLARI
                    elif 'text' in update['message']:
                        text = update['message']['text']
                        text_lower = text.lower()
                        
                        # Bekleyen PDF varsa ve numara yazılmışsa
                        if user_id in pending_pdfs and not text_lower.startswith('/'):
                            pdf_numara = text.strip()
                            pdf_data = pending_pdfs[user_id]
                            
                            # Dosyayı kaydet
                            with open(f'pdf_files/{user_id}_{pdf_data["file_name"]}', 'wb') as f:
                                f.write(pdf_data['file_content'])
                            
                            # Veritabanına kaydet
                            c.execute("INSERT INTO pdfs (user_id, file_name, file_id, date, description) VALUES (?, ?, ?, ?, ?)",
                                     (user_id, pdf_data['file_name'], pdf_data['file_id'], 
                                      pdf_data['date'], pdf_numara))
                            conn.commit()
                            
                            # Pending'den sil
                            del pending_pdfs[user_id]
                            
                            requests.post(URL + "sendMessage", 
                                        json={"chat_id": chat_id, 
                                              "text": f"✅ PDF kaydedildi!\n📄 {pdf_data['file_name']}\n🔢 Numara: {pdf_numara}"})
                        
                        elif text_lower == '/iptal':
                            if user_id in pending_pdfs:
                                pdf_name = pending_pdfs[user_id]['file_name']
                                del pending_pdfs[user_id]
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, 
                                                  "text": f"❌ İptal edildi: {pdf_name}\nPDF kaydedilmedi."})
                            else:
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, 
                                                  "text": "ℹ️ İptal edilecek bekleyen PDF yok"})
                        
                        elif text_lower == '/start' or text_lower == '/help' or text_lower == '/komutlar':
                            help_msg = f"""📚 PDF Botuna Hoşgeldin {user_name}!

🤖 Bu bot, PDF dosyalarını kaydetmenize, düzenlemenize ve yönetmenize yardımcı olur.

📋 TÜM KOMUTLAR VE AÇIKLAMALARI:

📤 PDF KAYDETME:
• Direkt PDF dosyası gönderin
  → Bot sizden bir numara ister
  → Numarayı yazın (örn: 101, 205)
  → PDF kaydedilir
  → Aynı dosya tekrar gönderilirse uyarı verir

📚 /pdf_liste
  → Kaydettiğiniz tüm PDF'leri numaralı liste halinde gösterir
  → Her PDF'in numarası ve tarihini gösterir

🔍 /ara [kelime]
  → PDF dosyalarında isim araması yapar
  → Örnek: /ara ders
  → Bulunan tüm eşleşmeleri listeler

🗑️ /pdf_sil [numara]
  → Numarasıyla PDF'i hem dosyadan hem veritabanından siler
  → Örnek: /pdf_sil 1
  → Önce /pdf_liste ile numaraları kontrol edin

✏️ /pdf_degistir [numara] [yeni_isim]
  → PDF'in ismini değiştirir
  → .pdf uzantısı otomatik eklenir
  → Örnek: /pdf_degistir 1 matematik_notları

❓ /help
  → Bu yardım menüsünü gösterir

🚫 /iptal
  → Bekleyen PDF kaydını iptal eder
  → PDF gönderdikten sonra numara yazmak istemezseniz kullanın

💡 İPUCU: Önce /pdf_liste ile PDF'lerinizi görün, sonra numara kullanarak işlem yapın!"""
                            requests.post(URL + "sendMessage", 
                                        json={"chat_id": chat_id, 
                                              "text": help_msg})
                        
                        elif text_lower == '/pdf_liste':
                            c.execute("SELECT file_name, date, description FROM pdfs WHERE user_id=?", (user_id,))
                            pdfs = c.fetchall()
                            
                            if pdfs:
                                liste = f"📚 {user_name}'in PDF'leri:\n\n"
                                for i, pdf in enumerate(pdfs, 1):
                                    liste += f"{i}. {pdf[0]}\n   🔢 {pdf[2]} | 📅 {pdf[1][:10]}\n\n"
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, "text": liste})
                            else:
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, "text": "📭 Henüz PDF kaydetmediniz"})
                        
                        elif text_lower.startswith('/ara '):
                            arama = text[5:]
                            c.execute("SELECT file_name FROM pdfs WHERE user_id=? AND file_name LIKE ?", 
                                     (user_id, f'%{arama}%'))
                            sonuclar = c.fetchall()
                            
                            if sonuclar:
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, 
                                                  "text": f"🔍 Bulunan PDF'ler:\n" + "\n".join([f"• {s[0]}" for s in sonuclar])})
                            else:
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, "text": "❌ Arama sonucu bulunamadı"})
                        
                        elif text_lower.startswith('/pdf_sil '):
                            try:
                                numara = int(text[9:])
                                c.execute("SELECT id, file_name FROM pdfs WHERE user_id=?", (user_id,))
                                pdfs = c.fetchall()
                                
                                if 1 <= numara <= len(pdfs):
                                    pdf_id, file_name = pdfs[numara - 1]
                                    
                                    # Veritabanından sil
                                    c.execute("DELETE FROM pdfs WHERE id=?", (pdf_id,))
                                    conn.commit()
                                    
                                    # Dosyayı sil
                                    try:
                                        os.remove(f'pdf_files/{user_id}_{file_name}')
                                    except:
                                        pass
                                    
                                    requests.post(URL + "sendMessage", 
                                                json={"chat_id": chat_id, 
                                                      "text": f"🗑️ PDF silindi: {file_name}"})
                                else:
                                    requests.post(URL + "sendMessage", 
                                                json={"chat_id": chat_id, 
                                                      "text": "❌ Geçersiz numara! /pdf_liste ile kontrol et"})
                            except:
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, 
                                                  "text": "❌ Kullanım: /pdf_sil [numara]\nÖrnek: /pdf_sil 1"})
                        
                        elif text_lower.startswith('/pdf_degistir '):
                            try:
                                parts = update['message']['text'].split(' ', 2)
                                if len(parts) >= 3:
                                    numara = int(parts[1])
                                    yeni_isim = parts[2]
                                    
                                    if not yeni_isim.endswith('.pdf'):
                                        yeni_isim += '.pdf'
                                    
                                    c.execute("SELECT id, file_name FROM pdfs WHERE user_id=?", (user_id,))
                                    pdfs = c.fetchall()
                                    
                                    if 1 <= numara <= len(pdfs):
                                        pdf_id, eski_isim = pdfs[numara - 1]
                                        
                                        # Dosya ismini değiştir
                                        try:
                                            os.rename(f'pdf_files/{user_id}_{eski_isim}', 
                                                     f'pdf_files/{user_id}_{yeni_isim}')
                                        except:
                                            pass
                                        
                                        # Veritabanını güncelle
                                        c.execute("UPDATE pdfs SET file_name=? WHERE id=?", (yeni_isim, pdf_id))
                                        conn.commit()
                                        
                                        requests.post(URL + "sendMessage", 
                                                    json={"chat_id": chat_id, 
                                                          "text": f"✏️ İsim değiştirildi:\n📄 {eski_isim}\n➡️ {yeni_isim}"})
                                    else:
                                        requests.post(URL + "sendMessage", 
                                                    json={"chat_id": chat_id, 
                                                          "text": "❌ Geçersiz numara! /pdf_liste ile kontrol et"})
                                else:
                                    requests.post(URL + "sendMessage", 
                                                json={"chat_id": chat_id, 
                                                      "text": "❌ Kullanım: /pdf_degistir [numara] [yeni_isim]\nÖrnek: /pdf_degistir 1 kitap.pdf"})
                            except:
                                requests.post(URL + "sendMessage", 
                                            json={"chat_id": chat_id, 
                                                  "text": "❌ Kullanım: /pdf_degistir [numara] [yeni_isim]\nÖrnek: /pdf_degistir 1 kitap.pdf"})
                    
                    last_update_id = update["update_id"] + 1
                    
        except Exception as e:
            print(f"❌ Hata: {e}")
        
        time.sleep(2)

# Botu başlat
threading.Thread(target=telegram_bot, daemon=True).start()

@app.route('/')
def home():
    return "📚 PDF Botu Aktif!"

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
