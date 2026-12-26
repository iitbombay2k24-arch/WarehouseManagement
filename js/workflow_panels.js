(() => {
    const safe = value => String(value ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
    function panel(title, content, submit, save) {
        const d = document.createElement('dialog')
        d.className = 'warehouse-panel'
        d.innerHTML = `<form><header><h2>${title}</h2><button type="button" aria-label="Close">×</button></header>
            ${content}<output role="status"></output>
            ${submit ? '<button type="submit" class="btn btn-primary">'+submit+'</button>' : ''}</form>`
        document.body.append(d)
        d.querySelector('header button').onclick = () => d.close()
        d.onclose = () => d.remove()
        d.onsubmit = async e => {
            e.preventDefault()
            if (!save) return
            const button = d.querySelector('[type=submit]')
            button.disabled = true
            try {
                await save(new FormData(e.target))
                d.close()
                window.showToast('Saved','success')
            } catch (error) {
                d.querySelector('output').textContent = error.message
                button.disabled = false
            }
        }
        d.showModal()
        return d
    }
    window.autoPutawayGRN = id => {
        const rows = DataManager.getReceiving()
        const receipt = rows.find(r => r.id === id)
        if (!receipt || receipt.status !== 'Passed' || receipt.putaway) return
        const locations = [...new Set(DataManager.getInventory().map(i => i.location).filter(Boolean))]
        const count = l => rows.filter(r => r.putaway === l).length
        locations.sort((a,b)=>count(a)-count(b))
        panel('Auto Put-away', `<p>${safe(id)} · ${safe(receipt.supplier)}</p>
            <label>Storage location<input name="bin" required maxlength="40" list="bins" value="${safe(locations[0])}"></label>
            <datalist id="bins">${locations.map(l=>'<option>'+safe(l)+'</option>').join('')}</datalist>
            <p>Check space before confirming. The suggestion uses the fewest assigned receipts. Inventory quantities stay unchanged.</p>`,
            'Confirm location', async data => {
                const bin = data.get('bin').trim()
                if (!/^[A-Za-z0-9 _.-]{1,40}$/.test(bin)) throw Error('Enter a valid storage location.')
                const res = await fetch('/api/putaway', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,bin})})
                if (!res.ok) throw Error('Receipt changed or unavailable. Refresh receiving.')
                originalSetItem.call(localStorage, 'wms_receiving', JSON.stringify(await res.json()))
                window.refreshReceivingTable()
            })
    }
    window.showTestParameters = () => {
        const holds = DataManager.getQualityHolds()
        panel('Test Parameters', `<p>Recorded quality issues by batch</p>${holds.map(h=>`<p><strong>${safe(h.batch)} · ${safe(h.product)}</strong><br>${safe(h.reason)}</p>`).join('') || 'No holds'}
            <label>Inspection checklist for this browser<textarea name="checks" rows="5" required placeholder="Test, unit and approved limit">${safe(localStorage.getItem('qualityChecklist'))}</textarea></label>`,
            'Save checklist', data => localStorage.setItem('qualityChecklist',data.get('checks')))
    }
    function applyPreferences() {
        const badge=document.getElementById('notificationBadge')
        if (badge) badge.hidden=localStorage.getItem('hideNotificationCount')==='true'
    }
    document.addEventListener('DOMContentLoaded',applyPreferences)
    window.showNotificationsSetup = () => panel('Notification Setup',
        `<label><input type="checkbox" name="badge" ${localStorage.getItem('hideNotificationCount')==='true'?'':'checked'}> Show the unread count in this browser</label><p>Alerts remain available in Alerts Hub.</p>`,
        'Save preference', data => {
            localStorage.setItem('hideNotificationCount',String(!data.has('badge')))
            applyPreferences()
        })
    window.showIntegrationAccess = () => panel('Developer API Keys',
        '<p>This local app has no API key issuing service. Credentials are not displayed here.</p><h3>Integration status</h3>'+
        DataManager.getIntegrations().map(i=>`<p>${safe(i.name)} · ${safe(i.status)}</p>`).join(''))
    window.showWarehouseModel = () => {
        const stock=DataManager.getInventory()
        const d=panel('3D inventory view', `<p>Inventory locations · schematic layout</p>
            <div class="rack-scene"><div class="rack-grid">${stock.map(i=>`<div title="${safe(i.item)}">${safe(i.location)}<br>${safe(i.currentStock)}</div>`).join('') || 'No stock'}</div></div>
            <label>Rotate view<input type="range" min="-45" max="45" value="-15"></label>`)
        const slider=d.querySelector('input')
        slider.oninput=()=>d.querySelector('.rack-grid').style.transform='rotateX(28deg) rotateZ('+slider.value+'deg)'
        slider.oninput()
    }
})()
