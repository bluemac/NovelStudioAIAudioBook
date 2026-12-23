type CharacterVoice={id:number;name:string;voice_id:string;voice_provider:string|null};

/** Identify only known matches; an unavailable default provider is ambiguous. */
export function sharedVoiceNames(character:CharacterVoice, characters:CharacterVoice[], defaultProvider:string|undefined):string[] {
 const provider=character.voice_provider||defaultProvider;
 if(!provider)return [];
 return characters.filter(other=>other.id!==character.id && other.voice_id===character.voice_id
  && (other.voice_provider||defaultProvider)===provider).map(other=>other.name);
}

export function sharesNarratorVoice(character:CharacterVoice, defaultProvider:string|undefined):boolean {
 return !!defaultProvider && character.voice_id==='en-us' && (character.voice_provider||defaultProvider)===defaultProvider;
}
