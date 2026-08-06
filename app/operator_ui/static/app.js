const modal=document.getElementById('scan-modal');
document.querySelectorAll('[data-open-scan]').forEach(b=>b.addEventListener('click',()=>{modal.hidden=false;document.body.style.overflow='hidden';}));
document.querySelectorAll('[data-close-scan]').forEach(b=>b.addEventListener('click',()=>{modal.hidden=true;document.body.style.overflow='';}));
modal?.addEventListener('click',e=>{if(e.target===modal){modal.hidden=true;document.body.style.overflow='';}});
document.getElementById('scan-form')?.addEventListener('submit',e=>{const input=e.target.querySelector('[name=advertiser_input]');const error=e.target.querySelector('.form-error');if(!/AR[0-9A-Za-z_-]{8,}/.test(input.value)){e.preventDefault();error.hidden=false;input.focus();}else{error.hidden=true;}});
