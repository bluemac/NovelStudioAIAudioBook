type CharacterVoice={id:number;name:string;voice_id:string;voice_provider:string|null;effective_voice_identity?:string|null;matches_narrator_voice?:boolean|null};

/** Identify only known matches; an unavailable default provider is ambiguous. */
export function sharedVoiceNames(character:CharacterVoice, characters:CharacterVoice[], defaultProvider:string|undefined):string[] {
 const provider=character.voice_provider||defaultProvider;
 if(!provider)return [];
 return characters.filter(other=>other.id!==character.id && (other.voice_provider||defaultProvider)===provider
  && (character.effective_voice_identity&&other.effective_voice_identity
      ? character.effective_voice_identity===other.effective_voice_identity
      : other.voice_id===character.voice_id)).map(other=>other.name);
}

export function sharesNarratorVoice(character:CharacterVoice, defaultProvider:string|undefined):boolean {
 if(typeof character.matches_narrator_voice==='boolean')return character.matches_narrator_voice;
 return !!defaultProvider && character.voice_id==='en-us' && (character.voice_provider||defaultProvider)===defaultProvider;
}
