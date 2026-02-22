import os
import json
import requests
import re
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Set, Tuple
import logging
from telegram import Bot, InputMediaPhoto, InputMediaVideo
from bs4 import BeautifulSoup
import asyncio
from urllib.parse import urlparse, urljoin, quote_plus
import hashlib
from collections import deque
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from requests.adapters import HTTPAdapter
import io
from itertools import combinations
import pickle
from functools import lru_cache
import aiofiles
from typing import Coroutine

try:
    import uvloop
    # asyncio.set_event_loop_policy(uvloop.EventLoopPolicy()) # Deprecated
except ImportError:
    pass

try:
    import cloudscraper
except ImportError:
    cloudscraper = None

# Configuração de logging otimizada
logging.basicConfig(
    level=logging.INFO,  # INFO para ver o que está acontecendo
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class FastMediaDownloaderBot:
    """Bot otimizado para máxima performance"""
    
    def __init__(self, config_file: str = "config.json"):
        self.config = self.load_config(config_file)
        self.temp_dir = Path(self.config.get("temp_media_dir", "./temp_media"))
        self.temp_dir.mkdir(exist_ok=True)
        
        # Configurações de performance
        self.download_concurrency = int(self.config.get("download_concurrency", 16))
        self.send_concurrency = int(self.config.get("send_concurrency", 8))
        self.page_concurrency = int(self.config.get("page_concurrency", 12))
        self.detail_concurrency = int(self.config.get("detail_concurrency", 16))
        self.batch_size = int(self.config.get("batch_size", 20))
        
        # Semáforos para controle
        self.download_semaphore = asyncio.Semaphore(self.download_concurrency)
        self.send_semaphore = asyncio.Semaphore(self.send_concurrency)
        
        # Bot Telegram Principal e cache para múltiplos bots
        cfg_token = self.config.get("telegram_token")
        env_token = os.getenv("TELEGRAM_TOKEN")
        self.default_token = env_token or cfg_token
        if not self.default_token:
            raise RuntimeError("TELEGRAM_TOKEN não configurado")
        
        self.bots = {}
        self.bots[self.default_token] = Bot(token=self.default_token)
        self.telegram_bot = self.bots[self.default_token]
        
        self.channel_id = os.getenv("TELEGRAM_CHANNEL_ID") or self.config.get("telegram_channel_id")
        self.channel_username = os.getenv("TELEGRAM_CHANNEL_USERNAME") or self.config.get("telegram_channel_username")
        self.allowed_media_types = set(self.config.get("allowed_media_types", ["photo", "video"]))
        
        # Cache e deduplicação otimizados
        self.processed_store_path = Path(self.config.get("processed_store", "./processed_media.json"))
        self.dedup_max_entries = int(self.config.get("dedup_max_entries", 10000))
        self.seen_urls: Set[str] = set()
        self.seen_hashes: Set[str] = set()
        self.url_buffer: deque = deque(maxlen=self.dedup_max_entries)
        self.hash_buffer: deque = deque(maxlen=self.dedup_max_entries)
        
        # Configurações de busca
        self.pages_per_hashtag = int(self.config.get("pages_per_hashtag", 2))
        self.max_candidates_per_page = int(self.config.get("max_candidates_per_page", 50))
        self.max_media_per_hashtag = int(self.config.get("max_media_per_hashtag", 200))
        self.page_delay_sec = float(self.config.get("page_delay_sec", 0.1))
        self.rate_limit_backoff_sec = float(self.config.get("rate_limit_backoff_sec", 5))
        self.max_search_retries = int(self.config.get("max_search_retries", 1))
        self.request_timeout_sec = int(self.config.get("request_timeout_sec", 8))
        
        # Base domains
        self.base_domains = self.config.get("base_domains", [
            "https://www.erome.com",
            "https://erome.com"
        ])
        
        # Limpeza
        self.temp_ttl_minutes = int(self.config.get("temp_ttl_minutes", 30))
        self.cleanup_after_each_item = bool(self.config.get("cleanup_after_each_item", False))
        
        # Session otimizada
        self._init_session()
        self.website_url = self.config.get("website_url", "")
        self.hashtags = self.config.get("hashtags", [])
        self.hashtag_channels = self.config.get("hashtag_channels", {})
        self.all_search_hashtags = list(set(self.hashtags + list(self.hashtag_channels.keys())))
        
        # Cache de processamento
        self._processing_cache = {}
        self._last_cleanup = time.time()
        
        logger.info("Bot inicializado (modo performance)")
        self.load_processed()
    
    def _init_session(self):
        """Inicializa session com pool grande e cookies"""
        try:
            self.session = cloudscraper.create_scraper() if cloudscraper else requests.Session()
        except:
            self.session = requests.Session()
        
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept-Language': 'fr-FR,fr;q=0.9,en-US;q=0.7,pt-BR;q=0.6'
        })
        
        # Cookies de maioridade
        try:
            for domain in ['.erome.com', 'www.erome.com', 'fr.erome.com', '.fr.erome.com']:
                self.session.cookies.set('over18', '1', domain=domain)
                self.session.cookies.set('age_gate', '1', domain=domain)
                self.session.cookies.set('age_verified', '1', domain=domain)
        except:
            pass
        
        adapter = HTTPAdapter(
            pool_connections=100,
            pool_maxsize=100,
            max_retries=0,
            pool_block=False
        )
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)
    
    def load_config(self, config_file: str) -> Dict:
        """Carrega configurações"""
        if not os.path.exists(config_file):
            default_config = {
                "telegram_token": "seu_token_aqui",
                "telegram_channel_id": "@seu_canal_padrao",
                "hashtag_channels": {
                    "#modelo1": "@canal_modelo1",
                    "#modelo2": {
                        "photo": "@canal_fotos_modelo2",
                        "video": "@canal_videos_modelo2"
                    },
                    "#modelo_outro_bot": {
                        "photo": "@canal_fotos_outro",
                        "video": "@canal_videos_outro",
                        "token": "token_do_segundo_bot_aqui"
                    }
                },
                "hashtags": ["#modelo1", "#modelo2", "#modelo_outro_bot"],
                "website_url": "https://exemplo.com",
                "temp_media_dir": "./temp_media",
                "download_concurrency": 16,
                "send_concurrency": 8,
                "page_concurrency": 12,
                "detail_concurrency": 16,
                "batch_size": 20,
                "pages_per_hashtag": 2,
                "max_media_per_hashtag": 200
            }
            with open(config_file, "w", encoding="utf-8") as f:
                json.dump(default_config, f, indent=2, ensure_ascii=False)
            logger.info(f"Config criada: {config_file}")
            return default_config
        
        with open(config_file, "r", encoding="utf-8") as f:
            return json.load(f)
    
    def get_target_channel(self, hashtag: str, media_type: str) -> str:
        """Obtém o canal de destino baseado na hashtag e tipo de mídia (fotos/videos)"""
        if hashtag in self.hashtag_channels:
            target = self.hashtag_channels[hashtag]
            if isinstance(target, dict):
                return target.get(media_type, target.get("default", self.channel_id))
            elif isinstance(target, str) and target:
                return target
        return self.channel_id
    
    def get_target_bot(self, hashtag: str) -> Bot:
        """Obtém a instância correta do bot para a hashtag baseada no token configurado"""
        if hashtag in self.hashtag_channels:
            target = self.hashtag_channels[hashtag]
            if isinstance(target, dict) and "token" in target and target["token"]:
                token = target["token"]
                if token not in self.bots:
                    self.bots[token] = Bot(token=token)
                return self.bots[token]
        return self.telegram_bot

    @lru_cache(maxsize=512)
    def normalize_url(self, url: str) -> str:
        """Cache de URLs normalizadas"""
        try:
            p = urlparse(url)
            path = p.path.rstrip('/')
            return f"{p.scheme}://{p.netloc}{path}"
        except:
            return url
    
    def load_processed(self):
        """Carrega deduplicação do disco"""
        try:
            if self.processed_store_path.exists():
                with open(self.processed_store_path, "rb") as f:
                    data = pickle.load(f) or {}
                    urls = data.get("urls", [])
                    hashes = data.get("hashes", [])
                    self.seen_urls = set(urls)
                    self.seen_hashes = set(hashes)
                    for u in urls[-self.dedup_max_entries:]:
                        self.url_buffer.append(u)
                    for h in hashes[-self.dedup_max_entries:]:
                        self.hash_buffer.append(h)
        except:
            with open(self.processed_store_path, "wb") as f:
                pickle.dump({"urls": [], "hashes": []}, f)
    
    def save_processed(self):
        """Salva deduplicação no disco"""
        try:
            with open(self.processed_store_path, "wb") as f:
                pickle.dump({
                    "urls": list(self.url_buffer),
                    "hashes": list(self.hash_buffer)
                }, f)
        except Exception as e:
            logger.error(f"Erro ao salvar: {e}")
    
    def record_seen(self, url: str, content_hash: str = None):
        """Registra URL/hash visto"""
        u = self.normalize_url(url)
        if u not in self.seen_urls:
            self.seen_urls.add(u)
            self.url_buffer.append(u)
        if content_hash and content_hash not in self.seen_hashes:
            self.seen_hashes.add(content_hash)
            self.hash_buffer.append(content_hash)
    
    def compute_bytes_hash(self, data: bytes) -> Optional[str]:
        """Hash rápido"""
        if not data:
            return None
        try:
            return hashlib.md5(data).hexdigest()  # MD5 é mais rápido que SHA256
        except:
            return None
    
    async def download_media_bytes(self, media_url: str, referer: str = None) -> Tuple[Optional[bytes], Optional[str]]:
        """Download otimizado em bytes"""
        try:
            # URL absoluta
            if media_url.startswith('/'):
                media_url = urljoin(referer or self.website_url, media_url)
            elif not media_url.startswith('http'):
                media_url = urljoin(referer or self.website_url, media_url)
            
            async with self.download_semaphore:
                response = await asyncio.to_thread(
                    self._get_with_timeout,
                    media_url,
                    referer
                )
                
                if response is None:
                    return None, None
                
                content = response.content
                name = media_url.split('/')[-1].split('?')[0] or f"media_{int(time.time())}.bin"
                
                return content, name
        except Exception as e:
            logger.error(f"Erro download: {e}")
            return None, None
    
    def _get_with_timeout(self, url: str, referer: str) -> Optional[requests.Response]:
        """GET com timeout"""
        try:
            headers = dict(self.session.headers)
            headers['Referer'] = referer or self.website_url
            response = self.session.get(
                url,
                headers=headers,
                timeout=self.request_timeout_sec,
                stream=True,
                allow_redirects=True
            )
            response.raise_for_status()
            return response
        except:
            return None
    
    async def prepare_media_fast(self, media_item: Dict) -> Optional[Dict]:
        """Preparação rápida de mídia com hashtag validação"""
        try:
            # Valida hashtag existente
            if 'hashtag' not in media_item or not media_item['hashtag']:
                logger.warning(f"Item sem hashtag ignorado: {media_item.get('url')}")
                return None
            
            nu = self.normalize_url(media_item.get('url', ''))
            if nu in self.seen_urls:
                return None
            
            data, name = await self.download_media_bytes(
                media_item['url'],
                media_item.get('referer')
            )
            
            if not data:
                return None
            
            # Tipo de mídia pela extensão
            ext = Path(name or "").suffix.lower()
            if ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp']:
                mt = "photo"
            elif ext in ['.mp4', '.webm', '.mkv']:
                mt = "video"
            else:
                return None
            
            if mt not in self.allowed_media_types:
                return None
            
            ch = self.compute_bytes_hash(data)
            if ch and ch in self.seen_hashes:
                self.record_seen(nu, ch)
                return None
            
            self.record_seen(nu, ch)
            
            return {
                'buffer': data,
                'filename': name,
                'type': mt,
                'url': nu,
                'hash': ch,
                'hashtag': media_item['hashtag']
            }
        except Exception as e:
            logger.error(f"Erro na preparação de mídia: {e}")
            return None
    
    async def send_to_telegram_fast(self, data: bytes, media_type: str = "photo", caption: str = "", filename: str = None, channel_id: str = None, bot_instance: Bot = None) -> bool:
        """Envio rápido para Telegram"""
        try:
            bot = bot_instance if bot_instance else self.telegram_bot
            target_channel = channel_id or self.channel_id
            if not target_channel:
                logger.error("Nenhum canal de destino configurado")
                return False

            if not filename:
                filename = "media.jpg" if media_type == "photo" else "media.mp4"
            
            bio = io.BytesIO(data)
            
            try:
                bio.name = filename
            except:
                pass
            
            async with self.send_semaphore:
                try:
                    if media_type == "photo":
                        await bot.send_photo(
                            chat_id=target_channel,
                            photo=bio,
                            caption=caption,
                            read_timeout=30
                        )
                    elif media_type == "video":
                        await bot.send_video(
                            chat_id=target_channel,
                            video=bio,
                            caption=caption,
                            read_timeout=30
                        )
                    return True
                except Exception as e:
                    logger.error(f"Erro Telegram: {e}")
                    return False
        except:
            return False
    
    def _extract_media_from_album(self, album_url: str, hashtag: str) -> List[Dict]:
        """Extrai mídias de um álbum (detalhes) com hashtag"""
        try:
            response = self.session.get(album_url, timeout=self.request_timeout_sec)
            response.raise_for_status()
            
            # Checagem de Age Gate
            if "J'ai 18 ans" in response.text or "over18" in response.text:
                try:
                    self.session.cookies.set('over18', '1', domain='.erome.com')
                    self.session.cookies.set('over18', '1', domain='.fr.erome.com')
                    response = self.session.get(album_url, timeout=self.request_timeout_sec)
                except:
                    pass
            
            soup = BeautifulSoup(response.text, 'html.parser')
            media_list = []
            
            # Imagens
            for img in soup.find_all('img'):
                src = img.get('data-src') or img.get('src')
                if src and any(src.lower().endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.webp']):
                    media_list.append({
                        'url': urljoin(album_url, src),
                        'type': 'image',
                        'hashtag': hashtag,
                        'timestamp': datetime.now().isoformat(),
                        'referer': album_url
                    })
            
            # Vídeos
            for video in soup.find_all('video'):
                source = video.find('source')
                if source:
                    src = source.get('src')
                    if src and any(src.lower().endswith(ext) for ext in ['.mp4', '.webm']):
                        media_list.append({
                            'url': urljoin(album_url, src),
                            'type': 'video',
                            'hashtag': hashtag,
                            'timestamp': datetime.now().isoformat(),
                            'referer': album_url
                        })
            
            return media_list
        except:
            return []

    def _search_page_sync(self, search_url: str) -> List[Dict]:
        """Busca síncrona profunda (rápida) com fallback de domínios"""
        current_url = search_url
        max_retries = len(self.base_domains) + 1
        
        for attempt in range(max_retries):
            try:
                logger.info(f"Buscando página: {current_url}")
                response = self.session.get(current_url, timeout=self.request_timeout_sec)
                response.raise_for_status()
                
                # Age Gate na busca
                if "J'ai 18 ans" in response.text or "over18" in response.text:
                    logger.info("Age gate detectado na busca, tentando bypass...")
                    try:
                        self.session.cookies.set('over18', '1', domain='.erome.com')
                        self.session.cookies.set('over18', '1', domain='.fr.erome.com')
                        response = self.session.get(current_url, timeout=self.request_timeout_sec)
                    except:
                        pass
                
                soup = BeautifulSoup(response.text, 'html.parser')
                album_links = []
                
                # Extrai hashtag da URL de busca
                parsed_url = urlparse(current_url)
                query_params = dict(qc.split('=') for qc in parsed_url.query.split('&') if '=' in qc)
                hashtag = f"#{query_params.get('q', 'unknown')}"
                
                # Encontra álbuns
                for a in soup.find_all('a', href=True):
                    href = a['href']
                    if '/a/' in href or '/s/' in href:
                        full_url = urljoin(current_url, href)
                        if full_url not in self.seen_urls:
                            album_links.append(full_url)
                
                logger.info(f"Encontrados {len(album_links)} álbuns em {current_url}")
                
                # Processa álbuns encontrados
                media_list = []
                for album in album_links[:5]:  # Limite reduzido para teste/rapidez
                    items = self._extract_media_from_album(album, hashtag)
                    media_list.extend(items)
                
                return media_list

            except Exception as e:
                logger.error(f"Erro na busca {current_url}: {e}")
                
                # Tenta próximo domínio em caso de erro de conexão
                if attempt < max_retries - 1:
                    try:
                        # Pega o próximo domínio da lista
                        parsed = urlparse(current_url)
                        old_domain = f"{parsed.scheme}://{parsed.netloc}"
                        
                        # Encontra índice atual ou usa aleatório
                        import random
                        new_base = random.choice([d for d in self.base_domains if d not in old_domain])
                        
                        current_url = current_url.replace(old_domain, new_base)
                        logger.info(f"Tentando fallback para: {new_base}")
                        time.sleep(1)
                    except:
                        break
                else:
                    return []
        return []
    
    async def _search_single_hashtag(self, hashtag: str) -> List[Dict]:
        """Busca mídias para apenas uma única hashtag"""
        all_media = []
        try:
            term = hashtag.lstrip('#').strip()
            search_urls = []
            for page in range(1, self.pages_per_hashtag + 1):
                base_url = self.website_url or "https://www.erome.com"
                if base_url.endswith('/explore'):
                    base_url = base_url.replace('/explore', '')
                
                search_url = f"{base_url}/search?q={quote_plus(term)}"
                if page > 1:
                    search_url += f"&page={page}"
                search_urls.append(search_url)
            
            # Busca as páginas dessa tag
            for i in range(0, len(search_urls), self.page_concurrency):
                batch_urls = search_urls[i:i+self.page_concurrency]
                tasks = [
                    asyncio.to_thread(self._search_page_sync, url)
                    for url in batch_urls
                ]
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for result in results:
                    if isinstance(result, list):
                        all_media.extend(result)
                await asyncio.sleep(self.page_delay_sec)
                
            return all_media[:self.max_media_per_hashtag]
        except Exception as e:
            logger.error(f"Erro busca na tag {hashtag}: {e}")
            return []

    async def process_batch_fast(self, items: List[Dict]) -> int:
        """Processa lote rápido"""
        processed = 0
        
        try:
            # Prepara todos em paralelo
            prepare_tasks = [self.prepare_media_fast(item) for item in items]
            prepared = await asyncio.gather(*prepare_tasks, return_exceptions=True)
            
            # Filtra válidos
            valid = [p for p in prepared if p and isinstance(p, dict)]
            
            # Envia todos em paralelo
            send_tasks = [
                self.send_to_telegram_fast(
                    data=p['buffer'],
                    media_type=p['type'],
                    caption=f"Encontrado: {p.get('hashtag', '#')}",
                    filename=p.get('filename'),
                    channel_id=self.get_target_channel(p.get('hashtag', '#'), p['type']),
                    bot_instance=self.get_target_bot(p.get('hashtag', '#'))
                )
                for p in valid
            ]
            
            results = await asyncio.gather(*send_tasks, return_exceptions=True)
            processed = sum(1 for r in results if r is True)
            
            logger.info(f"Lote processado: {processed}/{len(items)} enviados")
            return processed
            
        except Exception as e:
            logger.error(f"Erro lote: {e}")
            return 0

    async def worker_hashtag_loop(self, hashtag: str):
        """Loop contínuo e isolado que processa sempre uma categoria específica."""
        check_interval = self.config.get("check_interval", 60)
        
        while True:
            try:
                start = time.time()
                
                media_list = await self._search_single_hashtag(hashtag)
                
                if media_list:
                    processed_total = 0
                    for i in range(0, len(media_list), self.batch_size):
                        batch = media_list[i:i+self.batch_size]
                        count = await self.process_batch_fast(batch)
                        processed_total += count
                    
                    elapsed = time.time() - start
                    logger.info(f"[{hashtag}] Ciclo concluído: {processed_total} enviados em {elapsed:.1f}s")
                
                await asyncio.sleep(check_interval)
                
            except Exception as e:
                logger.error(f"[{hashtag}] Loop worker erro: {e}")
                await asyncio.sleep(check_interval)

    async def run_fast_loop(self):
        """Dispara os trabalhadores paralelos de máxima performance e isolamento de rotas."""
        logger.info(f"Iniciando engine multi-workers para {len(self.all_search_hashtags)} categorias...")
        
        tasks = []
        # Cria um processo-worker para cada categoria que a gente configurou
        for hashtag in self.all_search_hashtags:
            tasks.append(asyncio.create_task(self.worker_hashtag_loop(hashtag)))
            
        # Tarefa de limpeza de fundo
        async def cleanup_loop():
            while True:
                await asyncio.sleep(300)
                self._cleanup_old_files()
        
        tasks.append(asyncio.create_task(cleanup_loop()))
        
        # Mantém todos os trabalhadores vivos simultaneamente
        await asyncio.gather(*tasks)

    def _cleanup_old_files(self):
        """Limpeza de arquivos antigos"""
        try:
            now = time.time()
            ttl = self.temp_ttl_minutes * 60
            
            for file in self.temp_dir.glob('*'):
                try:
                    if now - file.stat().st_mtime > ttl:
                        file.unlink()
                except:
                    pass
        except:
            pass
    
    def save_config(self):
        """Salva configurações"""
        with open("config.json", "w") as f:
            json.dump(self.config, f, indent=2)


# EXECUTAR
if __name__ == "__main__":
    bot = FastMediaDownloaderBot("config.json")
    
    try:
        asyncio.run(bot.run_fast_loop())
    except KeyboardInterrupt:
        logger.info("Parado pelo usuário")
        bot.save_processed()
